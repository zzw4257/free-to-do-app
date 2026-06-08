"""Microsoft Graph 同步服务。"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from fastapi import HTTPException

from lifetrace.integrations.microsoft_graph import (
    DEFAULT_SCOPES,
    MicrosoftGraphAdapter,
    MicrosoftGraphConfig,
    MicrosoftGraphError,
)
from lifetrace.repositories.sql_todo_repository import SqlTodoRepository
from lifetrace.schemas.sync import (
    SyncAccountStatus,
    SyncAuthUrlResponse,
    SyncCallbackResponse,
    SyncConflictListResponse,
    SyncConflictResponse,
    SyncRunResponse,
    SyncStatusResponse,
)
from lifetrace.schemas.todo import TodoCreate, TodoItemType, TodoPriority, TodoStatus, TodoUpdate
from lifetrace.services.todo_service import TodoService
from lifetrace.storage.database import db_base, sync_mgr, todo_mgr
from lifetrace.util.logging_config import get_logger
from lifetrace.util.settings import settings
from lifetrace.util.time_utils import get_utc_now, naive_as_utc

logger = get_logger()

PROVIDER_MICROSOFT = "microsoft"
TODO_TASK = "todo_task"
CALENDAR_EVENT = "calendar_event"
TODO_CURSOR = "todo_cursor"
CALENDAR_CURSOR = "calendar_cursor"
DEFAULT_IDENTITY = "Admin / ZZW4257"
_oauth_states: set[str] = set()


@dataclass
class SyncCounters:
    created: int = 0
    updated: int = 0
    deleted: int = 0
    conflicts: int = 0

    def merge(self, other: SyncCounters) -> None:
        self.created += other.created
        self.updated += other.updated
        self.deleted += other.deleted
        self.conflicts += other.conflicts


class SyncService:
    """FreeTodo 单用户 Microsoft Graph 同步服务。"""

    def __init__(self, graph_adapter: MicrosoftGraphAdapter | None = None):
        self._adapter = graph_adapter
        self._todo_service = TodoService(SqlTodoRepository(db_base))

    def get_status(self) -> SyncStatusResponse:
        account = sync_mgr.get_account(PROVIDER_MICROSOFT)
        last_run = sync_mgr.get_last_run(PROVIDER_MICROSOFT)
        conflicts = sync_mgr.list_conflicts(provider=PROVIDER_MICROSOFT, status="open")
        account_status = self._account_status(account)
        job_enabled = bool(settings.get("jobs.sync.enabled", False))
        interval = int(settings.get("jobs.sync.interval", 120) or 120)
        last_error = account_status.last_error or (last_run.get("error") if last_run else None)

        return SyncStatusResponse(
            server_url=self._server_url(),
            identity=str(settings.get("sync.identity", DEFAULT_IDENTITY) or DEFAULT_IDENTITY),
            job_enabled=job_enabled,
            job_interval_seconds=interval,
            microsoft=account_status,
            last_run=SyncRunResponse(**last_run) if last_run else None,
            open_conflicts=len(conflicts),
            todo_list_id=str(settings.get("sync.microsoft.todo_list_id", "default") or "default"),
            calendar_id=str(settings.get("sync.microsoft.calendar_id", "primary") or "primary"),
            last_error=last_error,
        )

    def build_auth_url(self, redirect_uri: str | None = None) -> SyncAuthUrlResponse:
        adapter = self._get_adapter(redirect_uri=redirect_uri)
        state = uuid4().hex
        _oauth_states.add(state)
        return SyncAuthUrlResponse(
            auth_url=adapter.build_auth_url(state=state, redirect_uri=redirect_uri),
            state=state,
            scopes=adapter.scopes,
        )

    def handle_callback(
        self,
        *,
        code: str,
        state: str | None,
        redirect_uri: str | None = None,
    ) -> SyncCallbackResponse:
        if state and state in _oauth_states:
            _oauth_states.discard(state)
        elif _oauth_states:
            raise HTTPException(status_code=400, detail="Microsoft OAuth state 不匹配")

        adapter = self._get_adapter(redirect_uri=redirect_uri)
        try:
            token_payload = adapter.exchange_code(code, redirect_uri=redirect_uri)
            expires_at = self._expires_at(token_payload)
            access_token = str(token_payload.get("access_token") or "")
            profile = adapter.get_me(access_token) if access_token else {}
        except MicrosoftGraphError as exc:
            sync_mgr.update_account_error(PROVIDER_MICROSOFT, str(exc))
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        scopes = str(token_payload.get("scope") or " ".join(adapter.scopes))
        account = sync_mgr.upsert_account(
            PROVIDER_MICROSOFT,
            display_name=profile.get("displayName") or profile.get("userPrincipalName"),
            tenant_id=str(settings.get("sync.microsoft.tenant", "common") or "common"),
            client_id=str(settings.get("sync.microsoft.client_id", "") or ""),
            external_user_id=profile.get("id"),
            scopes=scopes,
            access_token=access_token,
            refresh_token=token_payload.get("refresh_token"),
            expires_at=expires_at,
            enabled=True,
            last_error=None,
        )
        return SyncCallbackResponse(
            success=bool(account),
            message="Microsoft authorization saved on the FreeTodo server.",
            authorized=bool(account and account.get("access_token")),
        )

    def run_sync(self, *, trigger: str = "manual", provider: str = PROVIDER_MICROSOFT) -> SyncRunResponse:
        if provider != PROVIDER_MICROSOFT:
            raise HTTPException(status_code=400, detail="当前仅支持 Microsoft Graph 同步")

        run = sync_mgr.create_run(provider=provider, trigger=trigger)
        if not run or not run.get("id"):
            raise HTTPException(status_code=500, detail="无法创建同步运行记录")

        counters = SyncCounters()
        try:
            access_token = self._ensure_access_token()
            adapter = self._get_adapter()
            counters.merge(self._sync_remote_tasks(access_token, adapter))
            counters.merge(self._sync_local_tasks(access_token, adapter))
            counters.merge(self._sync_remote_events(access_token, adapter))
            counters.merge(self._sync_local_events(access_token, adapter))
            finished = sync_mgr.finish_run(
                run["id"],
                status="success",
                created_count=counters.created,
                updated_count=counters.updated,
                deleted_count=counters.deleted,
                conflict_count=counters.conflicts,
            )
            return SyncRunResponse(**finished)
        except Exception as exc:
            error = str(exc)
            logger.error("Microsoft 同步失败: %s", error, exc_info=True)
            sync_mgr.update_account_error(PROVIDER_MICROSOFT, error)
            finished = sync_mgr.finish_run(
                run["id"],
                status="error",
                created_count=counters.created,
                updated_count=counters.updated,
                deleted_count=counters.deleted,
                conflict_count=counters.conflicts,
                error=error,
            )
            if isinstance(exc, HTTPException):
                raise
            raise HTTPException(status_code=502, detail=error) from exc

    def list_conflicts(self, status: str | None = "open") -> SyncConflictListResponse:
        conflicts = sync_mgr.list_conflicts(provider=PROVIDER_MICROSOFT, status=status)
        return SyncConflictListResponse(
            total=len(conflicts),
            conflicts=[SyncConflictResponse(**conflict) for conflict in conflicts],
        )

    def resolve_conflict(self, conflict_id: int, resolution: str) -> SyncConflictResponse:
        allowed = {"local_wins", "remote_wins", "ignored"}
        if resolution not in allowed:
            raise HTTPException(status_code=400, detail=f"resolution 必须是: {', '.join(allowed)}")
        conflict = sync_mgr.resolve_conflict(conflict_id, resolution)
        if not conflict:
            raise HTTPException(status_code=404, detail="同步冲突不存在")
        return SyncConflictResponse(**conflict)

    def _sync_remote_tasks(
        self,
        access_token: str,
        adapter: MicrosoftGraphAdapter,
    ) -> SyncCounters:
        counters = SyncCounters()
        list_id = self._resolve_todo_list_id(access_token, adapter)
        cursor = sync_mgr.get_cursor_entity(
            provider=PROVIDER_MICROSOFT,
            resource_type=TODO_CURSOR,
            parent_external_id=list_id,
        )
        delta_link = cursor.get("delta_token") if cursor else None
        tasks, new_delta = adapter.list_todo_tasks_delta(
            access_token=access_token,
            list_id=list_id,
            delta_link=delta_link,
        )
        for task in tasks:
            result = self._apply_remote_task(task)
            counters.merge(result)
        if new_delta:
            sync_mgr.upsert_entity(
                PROVIDER_MICROSOFT,
                resource_type=TODO_CURSOR,
                todo_id=None,
                parent_external_id=list_id,
                delta_token=new_delta,
                last_synced_at=get_utc_now(),
                last_write_origin="remote",
            )
        return counters

    def _apply_remote_task(self, task: dict[str, Any]) -> SyncCounters:
        counters = SyncCounters()
        external_id = str(task.get("id") or "")
        if not external_id:
            return counters
        entity = sync_mgr.get_entity_by_external(
            provider=PROVIDER_MICROSOFT,
            resource_type=TODO_TASK,
            external_id=external_id,
        )

        if task.get("@removed"):
            if entity and entity.get("todo_id"):
                local = todo_mgr.get_todo(int(entity["todo_id"]))
                if local and self._local_changed(local, entity):
                    self._record_conflict(TODO_TASK, local, task, entity)
                    counters.conflicts += 1
                elif local:
                    self._todo_service.delete_todo(int(entity["todo_id"]))
                    counters.deleted += 1
            return counters

        remote_hash = stable_hash(microsoft_task_sync_payload(task))
        if entity and entity.get("todo_id"):
            local = todo_mgr.get_todo(int(entity["todo_id"]))
            if not local:
                return counters
            if self._local_changed(local, entity) and remote_hash != entity.get(
                "last_external_payload_hash"
            ):
                self._record_conflict(TODO_TASK, local, task, entity)
                counters.conflicts += 1
                return counters
            if remote_hash != entity.get("last_external_payload_hash"):
                self._todo_service.update_todo(
                    int(entity["todo_id"]),
                    microsoft_task_to_todo_update(task),
                )
                local = todo_mgr.get_todo(int(entity["todo_id"])) or local
                counters.updated += 1
            sync_mgr.upsert_entity(
                PROVIDER_MICROSOFT,
                resource_type=TODO_TASK,
                todo_id=int(entity["todo_id"]),
                external_id=external_id,
                parent_external_id=self._todo_list_id(),
                etag=task.get("@odata.etag") or task.get("etag"),
                change_key=task.get("changeKey"),
                last_synced_at=get_utc_now(),
                last_write_origin="remote",
                last_local_payload_hash=stable_hash(todo_to_microsoft_task_payload(local)),
                last_external_payload_hash=remote_hash,
            )
            return counters

        created = self._todo_service.create_todo(microsoft_task_to_todo_create(task))
        sync_mgr.upsert_entity(
            PROVIDER_MICROSOFT,
            resource_type=TODO_TASK,
            todo_id=created.id,
            external_id=external_id,
            parent_external_id=self._todo_list_id(),
            etag=task.get("@odata.etag") or task.get("etag"),
            change_key=task.get("changeKey"),
            last_synced_at=get_utc_now(),
            last_write_origin="remote",
            last_local_payload_hash=stable_hash(todo_to_microsoft_task_payload(created.model_dump())),
            last_external_payload_hash=remote_hash,
        )
        counters.created += 1
        return counters

    def _sync_local_tasks(
        self,
        access_token: str,
        adapter: MicrosoftGraphAdapter,
    ) -> SyncCounters:
        counters = SyncCounters()
        payload = todo_mgr.list_todos(limit=2000, offset=0, status=None)
        current_ids: set[int] = set()
        for todo in payload:
            if str(todo.get("item_type") or "VTODO").upper() == "VEVENT":
                continue
            current_ids.add(int(todo["id"]))
            result = self._push_local_task(todo, access_token, adapter)
            counters.merge(result)
        counters.merge(
            self._delete_missing_local_entities(
                resource_type=TODO_TASK,
                current_ids=current_ids,
                access_token=access_token,
                adapter=adapter,
            )
        )
        return counters

    def _push_local_task(
        self,
        todo: dict[str, Any],
        access_token: str,
        adapter: MicrosoftGraphAdapter,
    ) -> SyncCounters:
        counters = SyncCounters()
        todo_id = int(todo["id"])
        entity = sync_mgr.get_entity_by_todo(
            provider=PROVIDER_MICROSOFT,
            resource_type=TODO_TASK,
            todo_id=todo_id,
        )
        local_payload = todo_to_microsoft_task_payload(todo)
        local_hash = stable_hash(local_payload)
        list_id = self._resolve_todo_list_id(access_token, adapter)

        if not entity or not entity.get("external_id"):
            task = adapter.create_todo_task(
                access_token=access_token,
                list_id=list_id,
                payload=local_payload,
            )
            sync_mgr.upsert_entity(
                PROVIDER_MICROSOFT,
                resource_type=TODO_TASK,
                todo_id=todo_id,
                external_id=task.get("id"),
                parent_external_id=list_id,
                etag=task.get("@odata.etag") or task.get("etag"),
                change_key=task.get("changeKey"),
                last_synced_at=get_utc_now(),
                last_write_origin="local",
                last_local_payload_hash=local_hash,
                last_external_payload_hash=stable_hash(microsoft_task_sync_payload(task)),
            )
            counters.created += 1
            return counters

        if local_hash == entity.get("last_local_payload_hash"):
            return counters

        task = adapter.update_todo_task(
            access_token=access_token,
            list_id=list_id,
            task_id=str(entity["external_id"]),
            payload=local_payload,
        )
        sync_mgr.upsert_entity(
            PROVIDER_MICROSOFT,
            resource_type=TODO_TASK,
            todo_id=todo_id,
            external_id=entity.get("external_id"),
            parent_external_id=list_id,
            etag=task.get("@odata.etag") or task.get("etag"),
            change_key=task.get("changeKey"),
            last_synced_at=get_utc_now(),
            last_write_origin="local",
            last_local_payload_hash=local_hash,
            last_external_payload_hash=stable_hash(microsoft_task_sync_payload(task)),
        )
        counters.updated += 1
        return counters

    def _sync_remote_events(
        self,
        access_token: str,
        adapter: MicrosoftGraphAdapter,
    ) -> SyncCounters:
        counters = SyncCounters()
        calendar_id = self._calendar_id()
        cursor = sync_mgr.get_cursor_entity(
            provider=PROVIDER_MICROSOFT,
            resource_type=CALENDAR_CURSOR,
            parent_external_id=calendar_id,
        )
        start, end = self._calendar_window()
        events, new_delta = adapter.list_calendar_events_delta(
            access_token=access_token,
            calendar_id=calendar_id,
            start=start,
            end=end,
            delta_link=cursor.get("delta_token") if cursor else None,
        )
        for event in events:
            counters.merge(self._apply_remote_event(event))
        if new_delta:
            sync_mgr.upsert_entity(
                PROVIDER_MICROSOFT,
                resource_type=CALENDAR_CURSOR,
                todo_id=None,
                parent_external_id=calendar_id,
                delta_token=new_delta,
                last_synced_at=get_utc_now(),
                last_write_origin="remote",
            )
        return counters

    def _apply_remote_event(self, event: dict[str, Any]) -> SyncCounters:
        counters = SyncCounters()
        external_id = str(event.get("id") or "")
        if not external_id:
            return counters
        entity = sync_mgr.get_entity_by_external(
            provider=PROVIDER_MICROSOFT,
            resource_type=CALENDAR_EVENT,
            external_id=external_id,
        )

        if event.get("@removed"):
            if entity and entity.get("todo_id"):
                local = todo_mgr.get_todo(int(entity["todo_id"]))
                if local and self._local_changed(local, entity, calendar=True):
                    self._record_conflict(CALENDAR_EVENT, local, event, entity)
                    counters.conflicts += 1
                elif local:
                    self._todo_service.delete_todo(int(entity["todo_id"]))
                    counters.deleted += 1
            return counters

        remote_hash = stable_hash(microsoft_event_sync_payload(event))
        if entity and entity.get("todo_id"):
            local = todo_mgr.get_todo(int(entity["todo_id"]))
            if not local:
                return counters
            if self._local_changed(local, entity, calendar=True) and remote_hash != entity.get(
                "last_external_payload_hash"
            ):
                self._record_conflict(CALENDAR_EVENT, local, event, entity)
                counters.conflicts += 1
                return counters
            if remote_hash != entity.get("last_external_payload_hash"):
                self._todo_service.update_todo(
                    int(entity["todo_id"]),
                    microsoft_event_to_todo_update(event),
                )
                local = todo_mgr.get_todo(int(entity["todo_id"])) or local
                counters.updated += 1
            sync_mgr.upsert_entity(
                PROVIDER_MICROSOFT,
                resource_type=CALENDAR_EVENT,
                todo_id=int(entity["todo_id"]),
                external_id=external_id,
                parent_external_id=self._calendar_id(),
                etag=event.get("@odata.etag") or event.get("etag"),
                change_key=event.get("changeKey"),
                last_synced_at=get_utc_now(),
                last_write_origin="remote",
                last_local_payload_hash=stable_hash(todo_to_microsoft_event_payload(local)),
                last_external_payload_hash=remote_hash,
            )
            return counters

        created = self._todo_service.create_todo(microsoft_event_to_todo_create(event))
        sync_mgr.upsert_entity(
            PROVIDER_MICROSOFT,
            resource_type=CALENDAR_EVENT,
            todo_id=created.id,
            external_id=external_id,
            parent_external_id=self._calendar_id(),
            etag=event.get("@odata.etag") or event.get("etag"),
            change_key=event.get("changeKey"),
            last_synced_at=get_utc_now(),
            last_write_origin="remote",
            last_local_payload_hash=stable_hash(todo_to_microsoft_event_payload(created.model_dump())),
            last_external_payload_hash=remote_hash,
        )
        counters.created += 1
        return counters

    def _sync_local_events(
        self,
        access_token: str,
        adapter: MicrosoftGraphAdapter,
    ) -> SyncCounters:
        counters = SyncCounters()
        payload = todo_mgr.list_todos(limit=2000, offset=0, status=None)
        current_ids: set[int] = set()
        for todo in payload:
            if not todo_has_calendar_time(todo):
                continue
            current_ids.add(int(todo["id"]))
            counters.merge(self._push_local_event(todo, access_token, adapter))
        counters.merge(
            self._delete_missing_local_entities(
                resource_type=CALENDAR_EVENT,
                current_ids=current_ids,
                access_token=access_token,
                adapter=adapter,
            )
        )
        return counters

    def _push_local_event(
        self,
        todo: dict[str, Any],
        access_token: str,
        adapter: MicrosoftGraphAdapter,
    ) -> SyncCounters:
        counters = SyncCounters()
        todo_id = int(todo["id"])
        entity = sync_mgr.get_entity_by_todo(
            provider=PROVIDER_MICROSOFT,
            resource_type=CALENDAR_EVENT,
            todo_id=todo_id,
        )
        local_payload = todo_to_microsoft_event_payload(todo)
        local_hash = stable_hash(local_payload)
        calendar_id = self._calendar_id()

        if not entity or not entity.get("external_id"):
            event = adapter.create_calendar_event(
                access_token=access_token,
                calendar_id=calendar_id,
                payload=local_payload,
            )
            sync_mgr.upsert_entity(
                PROVIDER_MICROSOFT,
                resource_type=CALENDAR_EVENT,
                todo_id=todo_id,
                external_id=event.get("id"),
                parent_external_id=calendar_id,
                etag=event.get("@odata.etag") or event.get("etag"),
                change_key=event.get("changeKey"),
                last_synced_at=get_utc_now(),
                last_write_origin="local",
                last_local_payload_hash=local_hash,
                last_external_payload_hash=stable_hash(microsoft_event_sync_payload(event)),
            )
            counters.created += 1
            return counters

        if local_hash == entity.get("last_local_payload_hash"):
            return counters

        event = adapter.update_calendar_event(
            access_token=access_token,
            event_id=str(entity["external_id"]),
            payload=local_payload,
        )
        sync_mgr.upsert_entity(
            PROVIDER_MICROSOFT,
            resource_type=CALENDAR_EVENT,
            todo_id=todo_id,
            external_id=entity.get("external_id"),
            parent_external_id=calendar_id,
            etag=event.get("@odata.etag") or event.get("etag"),
            change_key=event.get("changeKey"),
            last_synced_at=get_utc_now(),
            last_write_origin="local",
            last_local_payload_hash=local_hash,
            last_external_payload_hash=stable_hash(microsoft_event_sync_payload(event)),
        )
        counters.updated += 1
        return counters

    def _delete_missing_local_entities(
        self,
        *,
        resource_type: str,
        current_ids: set[int],
        access_token: str,
        adapter: MicrosoftGraphAdapter,
    ) -> SyncCounters:
        counters = SyncCounters()
        entities = sync_mgr.list_entities(provider=PROVIDER_MICROSOFT, resource_type=resource_type)
        for entity in entities:
            todo_id = entity.get("todo_id")
            external_id = entity.get("external_id")
            entity_id = entity.get("id")
            if not todo_id or int(todo_id) in current_ids:
                continue
            if not external_id or not entity_id:
                continue
            if resource_type == TODO_TASK:
                adapter.delete_todo_task(
                    access_token=access_token,
                    list_id=self._resolve_todo_list_id(access_token, adapter),
                    task_id=str(external_id),
                )
            elif resource_type == CALENDAR_EVENT:
                adapter.delete_calendar_event(access_token=access_token, event_id=str(external_id))
            sync_mgr.mark_entity_deleted(int(entity_id))
            counters.deleted += 1
        return counters

    def _record_conflict(
        self,
        resource_type: str,
        local: dict[str, Any],
        remote: dict[str, Any],
        entity: dict[str, Any] | None,
    ) -> None:
        sync_mgr.create_conflict(
            provider=PROVIDER_MICROSOFT,
            resource_type=resource_type,
            todo_id=local.get("id"),
            external_id=(entity or {}).get("external_id") or remote.get("id"),
            local_snapshot=local,
            remote_snapshot=remote,
        )

    def _local_changed(
        self,
        todo: dict[str, Any],
        entity: dict[str, Any],
        *,
        calendar: bool = False,
    ) -> bool:
        payload = (
            todo_to_microsoft_event_payload(todo)
            if calendar
            else todo_to_microsoft_task_payload(todo)
        )
        return stable_hash(payload) != entity.get("last_local_payload_hash")

    def _ensure_access_token(self) -> str:
        account = sync_mgr.get_account(PROVIDER_MICROSOFT)
        if not account or not account.get("refresh_token"):
            raise HTTPException(status_code=409, detail="Microsoft 尚未授权")
        if account.get("access_token") and not self._token_expired(account.get("expires_at")):
            return str(account["access_token"])

        adapter = self._get_adapter()
        try:
            payload = adapter.refresh_token(str(account["refresh_token"]))
        except MicrosoftGraphError as exc:
            sync_mgr.update_account_error(PROVIDER_MICROSOFT, str(exc))
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        access_token = str(payload.get("access_token") or "")
        if not access_token:
            raise HTTPException(status_code=502, detail="Microsoft token refresh 未返回 access_token")
        sync_mgr.upsert_account(
            PROVIDER_MICROSOFT,
            access_token=access_token,
            refresh_token=payload.get("refresh_token") or account.get("refresh_token"),
            expires_at=self._expires_at(payload),
            scopes=payload.get("scope") or account.get("scopes"),
            last_error=None,
        )
        return access_token

    def _get_adapter(self, redirect_uri: str | None = None) -> MicrosoftGraphAdapter:
        if self._adapter:
            return self._adapter
        client_id = str(settings.get("sync.microsoft.client_id", "") or "").strip()
        if not client_id:
            raise HTTPException(status_code=409, detail="缺少 sync.microsoft.client_id")
        configured_redirect = str(settings.get("sync.microsoft.redirect_uri", "") or "").strip()
        resolved_redirect = redirect_uri or configured_redirect
        if not resolved_redirect:
            raise HTTPException(status_code=409, detail="缺少 sync.microsoft.redirect_uri")
        scopes = settings.get("sync.microsoft.scopes", DEFAULT_SCOPES)
        if isinstance(scopes, str):
            scopes = [scope for scope in scopes.split() if scope]
        self._adapter = MicrosoftGraphAdapter(
            MicrosoftGraphConfig(
                tenant=str(settings.get("sync.microsoft.tenant", "common") or "common"),
                client_id=client_id,
                client_secret=str(settings.get("sync.microsoft.client_secret", "") or "") or None,
                redirect_uri=resolved_redirect,
                scopes=list(scopes) if scopes else DEFAULT_SCOPES,
            )
        )
        return self._adapter

    def _account_status(self, account: dict[str, Any] | None) -> SyncAccountStatus:
        if not account:
            return SyncAccountStatus(
                provider=PROVIDER_MICROSOFT,
                authorized=False,
                enabled=False,
            )
        scopes_raw = account.get("scopes") or ""
        scopes = scopes_raw.split() if isinstance(scopes_raw, str) else []
        return SyncAccountStatus(
            provider=PROVIDER_MICROSOFT,
            authorized=bool(account.get("refresh_token")),
            enabled=bool(account.get("enabled")),
            display_name=account.get("display_name"),
            scopes=scopes,
            expires_at=account.get("expires_at"),
            last_error=account.get("last_error"),
        )

    @staticmethod
    def _expires_at(payload: dict[str, Any]) -> datetime:
        expires_in = int(payload.get("expires_in") or 3600)
        return get_utc_now() + timedelta(seconds=max(60, expires_in - 60))

    @staticmethod
    def _token_expired(expires_at: datetime | None) -> bool:
        if not expires_at:
            return True
        if expires_at.tzinfo is None:
            expires_at = naive_as_utc(expires_at)
        return expires_at <= get_utc_now() + timedelta(seconds=30)

    @staticmethod
    def _server_url() -> str:
        public_url = os.environ.get("FREETODO_SERVER_URL") or str(
            settings.get("server.public_url", "") or ""
        )
        if public_url:
            return public_url.rstrip("/")
        host = str(settings.get("server.host", "127.0.0.1") or "127.0.0.1")
        display_host = "127.0.0.1" if host == "0.0.0.0" else host
        return f"http://{display_host}:{settings.get('server.port', 8001)}"

    @staticmethod
    def _todo_list_id() -> str:
        return str(settings.get("sync.microsoft.todo_list_id", "default") or "default")

    def _resolve_todo_list_id(
        self,
        access_token: str,
        adapter: MicrosoftGraphAdapter,
    ) -> str:
        configured = self._todo_list_id()
        if configured not in ("", "default", "primary"):
            return configured

        lists = adapter.list_todo_lists(access_token)
        for task_list in lists:
            if task_list.get("wellknownListName") == "defaultList":
                return str(task_list["id"])
        if lists and lists[0].get("id"):
            return str(lists[0]["id"])
        raise HTTPException(status_code=409, detail="无法解析 Microsoft To Do 默认列表")

    @staticmethod
    def _calendar_id() -> str:
        return str(settings.get("sync.microsoft.calendar_id", "primary") or "primary")

    @staticmethod
    def _calendar_window() -> tuple[datetime, datetime]:
        now = get_utc_now()
        past_days = int(settings.get("sync.microsoft.calendar_window_past_days", 30) or 30)
        future_days = int(settings.get("sync.microsoft.calendar_window_future_days", 180) or 180)
        return now - timedelta(days=past_days), now + timedelta(days=future_days)


def execute_sync_job() -> None:
    """APScheduler 入口。"""
    if not settings.get("jobs.sync.enabled", False):
        return
    SyncService().run_sync(trigger="scheduled")


def todo_to_microsoft_task_payload(todo: dict[str, Any]) -> dict[str, Any]:
    due = todo.get("due") or todo.get("deadline")
    start = todo.get("dtstart") or todo.get("start_time")
    payload: dict[str, Any] = {
        "title": todo.get("summary") or todo.get("name") or "Untitled",
        "body": {
            "content": todo.get("description") or todo.get("user_notes") or "",
            "contentType": "text",
        },
        "status": "completed" if todo.get("status") == "completed" else (
            "inProgress" if int(todo.get("percent_complete") or 0) > 0 else "notStarted"
        ),
        "importance": _priority_to_importance(todo.get("priority")),
    }
    if due:
        payload["dueDateTime"] = graph_datetime(due, todo.get("tzid") or todo.get("time_zone"))
    if start:
        payload["startDateTime"] = graph_datetime(start, todo.get("tzid") or todo.get("time_zone"))
    if todo.get("completed_at"):
        payload["completedDateTime"] = graph_datetime(todo["completed_at"], "UTC")
    return payload


def microsoft_task_to_todo_create(task: dict[str, Any]) -> TodoCreate:
    status = TodoStatus.COMPLETED if task.get("status") == "completed" else TodoStatus.ACTIVE
    return TodoCreate(
        uid=task.get("id"),
        name=str(task.get("title") or "Microsoft To Do task"),
        summary=task.get("title"),
        description=_body_content(task.get("body")),
        item_type=TodoItemType.VTODO,
        status=status,
        priority=_importance_to_priority(task.get("importance")),
        due=parse_graph_datetime(task.get("dueDateTime")),
        deadline=parse_graph_datetime(task.get("dueDateTime")),
        dtstart=parse_graph_datetime(task.get("startDateTime")),
        start_time=parse_graph_datetime(task.get("startDateTime")),
        completed_at=parse_graph_datetime(task.get("completedDateTime")),
        percent_complete=100 if status == TodoStatus.COMPLETED else 0,
    )


def microsoft_task_to_todo_update(task: dict[str, Any]) -> TodoUpdate:
    status = TodoStatus.COMPLETED if task.get("status") == "completed" else TodoStatus.ACTIVE
    return TodoUpdate(
        name=str(task.get("title") or "Microsoft To Do task"),
        summary=task.get("title"),
        description=_body_content(task.get("body")),
        status=status,
        priority=_importance_to_priority(task.get("importance")),
        due=parse_graph_datetime(task.get("dueDateTime")),
        deadline=parse_graph_datetime(task.get("dueDateTime")),
        dtstart=parse_graph_datetime(task.get("startDateTime")),
        start_time=parse_graph_datetime(task.get("startDateTime")),
        completed_at=parse_graph_datetime(task.get("completedDateTime")),
        percent_complete=100 if status == TodoStatus.COMPLETED else 0,
    )


def todo_to_microsoft_event_payload(todo: dict[str, Any]) -> dict[str, Any]:
    start = todo.get("dtstart") or todo.get("start_time") or todo.get("due") or todo.get("deadline")
    end = todo.get("dtend") or todo.get("end_time")
    if not start:
        start = get_utc_now()
    if not end:
        end = ensure_datetime(start) + timedelta(minutes=30)
    tzid = todo.get("tzid") or todo.get("time_zone") or "UTC"
    payload: dict[str, Any] = {
        "subject": todo.get("summary") or todo.get("name") or "Untitled",
        "body": {
            "contentType": "text",
            "content": todo.get("description") or todo.get("user_notes") or "",
        },
        "start": graph_datetime(start, tzid),
        "end": graph_datetime(end, tzid),
        "isAllDay": bool(todo.get("is_all_day")),
        "importance": _priority_to_importance(todo.get("priority")),
        "showAs": "free" if todo.get("status") == "completed" else "busy",
    }
    if todo.get("location"):
        payload["location"] = {"displayName": todo.get("location")}
    if todo.get("categories"):
        payload["categories"] = [
            item.strip() for item in str(todo.get("categories")).split(",") if item.strip()
        ]
    return payload


def microsoft_event_to_todo_create(event: dict[str, Any]) -> TodoCreate:
    subject = str(event.get("subject") or "Microsoft calendar event")
    return TodoCreate(
        uid=event.get("iCalUId") or event.get("id"),
        name=subject,
        summary=subject,
        description=_body_content(event.get("body")),
        item_type=TodoItemType.VEVENT,
        status=TodoStatus.ACTIVE,
        priority=_importance_to_priority(event.get("importance")),
        dtstart=parse_graph_datetime(event.get("start")),
        start_time=parse_graph_datetime(event.get("start")),
        dtend=parse_graph_datetime(event.get("end")),
        end_time=parse_graph_datetime(event.get("end")),
        is_all_day=bool(event.get("isAllDay")),
        location=((event.get("location") or {}).get("displayName") if event.get("location") else None),
        categories=",".join(event.get("categories") or []) if event.get("categories") else None,
    )


def microsoft_event_to_todo_update(event: dict[str, Any]) -> TodoUpdate:
    subject = str(event.get("subject") or "Microsoft calendar event")
    return TodoUpdate(
        name=subject,
        summary=subject,
        description=_body_content(event.get("body")),
        item_type=TodoItemType.VEVENT,
        status=TodoStatus.ACTIVE,
        priority=_importance_to_priority(event.get("importance")),
        dtstart=parse_graph_datetime(event.get("start")),
        start_time=parse_graph_datetime(event.get("start")),
        dtend=parse_graph_datetime(event.get("end")),
        end_time=parse_graph_datetime(event.get("end")),
        is_all_day=bool(event.get("isAllDay")),
        location=((event.get("location") or {}).get("displayName") if event.get("location") else None),
        categories=",".join(event.get("categories") or []) if event.get("categories") else None,
    )


def microsoft_task_sync_payload(task: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": task.get("title"),
        "body": _body_content(task.get("body")),
        "status": task.get("status"),
        "importance": task.get("importance"),
        "dueDateTime": task.get("dueDateTime"),
        "startDateTime": task.get("startDateTime"),
        "completedDateTime": task.get("completedDateTime"),
        "removed": task.get("@removed"),
    }


def microsoft_event_sync_payload(event: dict[str, Any]) -> dict[str, Any]:
    return {
        "subject": event.get("subject"),
        "body": _body_content(event.get("body")),
        "start": event.get("start"),
        "end": event.get("end"),
        "isAllDay": event.get("isAllDay"),
        "importance": event.get("importance"),
        "location": event.get("location"),
        "categories": event.get("categories"),
        "removed": event.get("@removed"),
    }


def todo_has_calendar_time(todo: dict[str, Any]) -> bool:
    return bool(
        todo.get("dtstart")
        or todo.get("start_time")
        or todo.get("dtend")
        or todo.get("end_time")
        or todo.get("due")
        or todo.get("deadline")
    )


def graph_datetime(value: datetime | str, timezone: str | None) -> dict[str, str]:
    _ = timezone
    dt = ensure_datetime(value)
    if dt.tzinfo is None:
        dt = naive_as_utc(dt)
    dt_utc = dt.astimezone(UTC).replace(tzinfo=None)
    return {
        "dateTime": dt_utc.isoformat(timespec="seconds"),
        "timeZone": "UTC",
    }


def parse_graph_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    raw = value.get("dateTime") if isinstance(value, dict) else value
    if not raw:
        return None
    text = str(raw).replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = naive_as_utc(parsed)
    return parsed.astimezone(UTC)


def ensure_datetime(value: datetime | str) -> datetime:
    if isinstance(value, datetime):
        return value
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return naive_as_utc(parsed)
    return parsed


def stable_hash(payload: dict[str, Any]) -> str:
    normalized = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _body_content(value: Any) -> str | None:
    if not value:
        return None
    if isinstance(value, dict):
        content = value.get("content")
        return str(content) if content is not None else None
    return str(value)


def _priority_to_importance(priority: Any) -> str:
    value = str(priority or "none").lower()
    if value == "high":
        return "high"
    if value == "low":
        return "low"
    return "normal"


def _importance_to_priority(importance: Any) -> TodoPriority:
    value = str(importance or "normal").lower()
    if value == "high":
        return TodoPriority.HIGH
    if value == "low":
        return TodoPriority.LOW
    return TodoPriority.NONE
