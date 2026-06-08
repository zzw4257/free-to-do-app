"""同步模块数据库访问。"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import desc
from sqlalchemy.exc import SQLAlchemyError

from lifetrace.storage.models import SyncAccount, SyncConflict, SyncEntity, SyncRun
from lifetrace.storage.sql_utils import col
from lifetrace.util.logging_config import get_logger
from lifetrace.util.time_utils import get_utc_now

logger = get_logger()


class SyncManager:
    """同步模块数据库管理类。"""

    def __init__(self, db_base):
        self.db_base = db_base

    def get_account(self, provider: str = "microsoft") -> dict[str, Any] | None:
        try:
            with self.db_base.get_session() as session:
                account = (
                    session.query(SyncAccount)
                    .filter(
                        col(SyncAccount.provider) == provider,
                        col(SyncAccount.deleted_at).is_(None),
                    )
                    .order_by(desc(col(SyncAccount.updated_at)))
                    .first()
                )
                return self._account_to_dict(account) if account else None
        except SQLAlchemyError as exc:
            logger.error("获取同步账户失败: %s", exc)
            return None

    def upsert_account(self, provider: str = "microsoft", **kwargs: Any) -> dict[str, Any] | None:
        try:
            with self.db_base.get_session() as session:
                account = (
                    session.query(SyncAccount)
                    .filter(
                        col(SyncAccount.provider) == provider,
                        col(SyncAccount.deleted_at).is_(None),
                    )
                    .order_by(desc(col(SyncAccount.updated_at)))
                    .first()
                )
                if not account:
                    account = SyncAccount(provider=provider)
                    session.add(account)

                for key, value in kwargs.items():
                    if hasattr(account, key):
                        setattr(account, key, value)
                account.updated_at = get_utc_now()
                session.flush()
                return self._account_to_dict(account)
        except SQLAlchemyError as exc:
            logger.error("保存同步账户失败: %s", exc)
            return None

    def update_account_error(self, provider: str, error: str | None) -> None:
        self.upsert_account(provider, last_error=error)

    def create_run(self, *, provider: str, trigger: str) -> dict[str, Any] | None:
        try:
            with self.db_base.get_session() as session:
                run = SyncRun(provider=provider, trigger=trigger, status="running")
                session.add(run)
                session.flush()
                return self._run_to_dict(run)
        except SQLAlchemyError as exc:
            logger.error("创建同步运行记录失败: %s", exc)
            return None

    def finish_run(
        self,
        run_id: int,
        *,
        status: str,
        created_count: int = 0,
        updated_count: int = 0,
        deleted_count: int = 0,
        conflict_count: int = 0,
        error: str | None = None,
    ) -> dict[str, Any] | None:
        try:
            with self.db_base.get_session() as session:
                run = session.query(SyncRun).filter(col(SyncRun.id) == run_id).first()
                if not run:
                    return None
                run.status = status
                run.created_count = created_count
                run.updated_count = updated_count
                run.deleted_count = deleted_count
                run.conflict_count = conflict_count
                run.error = error
                run.finished_at = get_utc_now()
                run.updated_at = get_utc_now()
                session.flush()
                return self._run_to_dict(run)
        except SQLAlchemyError as exc:
            logger.error("完成同步运行记录失败: %s", exc)
            return None

    def get_last_run(self, provider: str = "microsoft") -> dict[str, Any] | None:
        try:
            with self.db_base.get_session() as session:
                run = (
                    session.query(SyncRun)
                    .filter(col(SyncRun.provider) == provider)
                    .order_by(desc(col(SyncRun.started_at)))
                    .first()
                )
                return self._run_to_dict(run) if run else None
        except SQLAlchemyError as exc:
            logger.error("获取最近同步运行记录失败: %s", exc)
            return None

    def get_entity_by_todo(
        self,
        *,
        provider: str,
        resource_type: str,
        todo_id: int,
    ) -> dict[str, Any] | None:
        try:
            with self.db_base.get_session() as session:
                entity = (
                    session.query(SyncEntity)
                    .filter(
                        col(SyncEntity.provider) == provider,
                        col(SyncEntity.resource_type) == resource_type,
                        col(SyncEntity.todo_id) == todo_id,
                        col(SyncEntity.deleted_at).is_(None),
                    )
                    .first()
                )
                return self._entity_to_dict(entity) if entity else None
        except SQLAlchemyError as exc:
            logger.error("按 todo 获取同步映射失败: %s", exc)
            return None

    def get_entity_by_external(
        self,
        *,
        provider: str,
        resource_type: str,
        external_id: str,
    ) -> dict[str, Any] | None:
        try:
            with self.db_base.get_session() as session:
                entity = (
                    session.query(SyncEntity)
                    .filter(
                        col(SyncEntity.provider) == provider,
                        col(SyncEntity.resource_type) == resource_type,
                        col(SyncEntity.external_id) == external_id,
                        col(SyncEntity.deleted_at).is_(None),
                    )
                    .first()
                )
                return self._entity_to_dict(entity) if entity else None
        except SQLAlchemyError as exc:
            logger.error("按外部 ID 获取同步映射失败: %s", exc)
            return None

    def list_entities(
        self,
        *,
        provider: str,
        resource_type: str,
    ) -> list[dict[str, Any]]:
        try:
            with self.db_base.get_session() as session:
                entities = (
                    session.query(SyncEntity)
                    .filter(
                        col(SyncEntity.provider) == provider,
                        col(SyncEntity.resource_type) == resource_type,
                        col(SyncEntity.deleted_at).is_(None),
                    )
                    .all()
                )
                return [self._entity_to_dict(entity) for entity in entities]
        except SQLAlchemyError as exc:
            logger.error("查询同步映射失败: %s", exc)
            return []

    def mark_entity_deleted(self, entity_id: int) -> bool:
        try:
            with self.db_base.get_session() as session:
                entity = session.query(SyncEntity).filter(col(SyncEntity.id) == entity_id).first()
                if not entity:
                    return False
                now = get_utc_now()
                entity.deleted_at = now
                entity.updated_at = now
                session.flush()
                return True
        except SQLAlchemyError as exc:
            logger.error("标记同步映射删除失败: %s", exc)
            return False

    def get_cursor_entity(
        self,
        *,
        provider: str,
        resource_type: str,
        parent_external_id: str,
    ) -> dict[str, Any] | None:
        try:
            with self.db_base.get_session() as session:
                entity = (
                    session.query(SyncEntity)
                    .filter(
                        col(SyncEntity.provider) == provider,
                        col(SyncEntity.resource_type) == resource_type,
                        col(SyncEntity.todo_id).is_(None),
                        col(SyncEntity.parent_external_id) == parent_external_id,
                        col(SyncEntity.deleted_at).is_(None),
                    )
                    .first()
                )
                return self._entity_to_dict(entity) if entity else None
        except SQLAlchemyError as exc:
            logger.error("获取同步游标失败: %s", exc)
            return None

    def upsert_entity(self, provider: str = "microsoft", **kwargs: Any) -> dict[str, Any] | None:
        try:
            with self.db_base.get_session() as session:
                resource_type = kwargs.get("resource_type")
                todo_id = kwargs.get("todo_id")
                external_id = kwargs.get("external_id")
                parent_external_id = kwargs.get("parent_external_id")

                q = session.query(SyncEntity).filter(
                    col(SyncEntity.provider) == provider,
                    col(SyncEntity.resource_type) == resource_type,
                    col(SyncEntity.deleted_at).is_(None),
                )
                if todo_id is not None:
                    q = q.filter(col(SyncEntity.todo_id) == todo_id)
                elif external_id:
                    q = q.filter(col(SyncEntity.external_id) == external_id)
                else:
                    q = q.filter(
                        col(SyncEntity.todo_id).is_(None),
                        col(SyncEntity.parent_external_id) == parent_external_id,
                    )

                entity = q.first()
                if not entity:
                    entity = SyncEntity(provider=provider, resource_type=resource_type)
                    session.add(entity)

                for key, value in kwargs.items():
                    if hasattr(entity, key):
                        setattr(entity, key, value)
                entity.updated_at = get_utc_now()
                session.flush()
                return self._entity_to_dict(entity)
        except SQLAlchemyError as exc:
            logger.error("保存同步映射失败: %s", exc)
            return None

    def create_conflict(
        self,
        *,
        provider: str,
        resource_type: str,
        todo_id: int | None,
        external_id: str | None,
        local_snapshot: dict[str, Any] | None,
        remote_snapshot: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        try:
            with self.db_base.get_session() as session:
                existing = (
                    session.query(SyncConflict)
                    .filter(
                        col(SyncConflict.provider) == provider,
                        col(SyncConflict.resource_type) == resource_type,
                        col(SyncConflict.status) == "open",
                        col(SyncConflict.deleted_at).is_(None),
                    )
                    .filter(
                        col(SyncConflict.todo_id) == todo_id
                        if todo_id is not None
                        else col(SyncConflict.external_id) == external_id
                    )
                    .first()
                )
                conflict = existing or SyncConflict(
                    provider=provider,
                    resource_type=resource_type,
                    todo_id=todo_id,
                    external_id=external_id,
                )
                if not existing:
                    session.add(conflict)
                conflict.local_snapshot = json.dumps(local_snapshot, ensure_ascii=False, default=str)
                conflict.remote_snapshot = json.dumps(
                    remote_snapshot,
                    ensure_ascii=False,
                    default=str,
                )
                conflict.status = "open"
                conflict.updated_at = get_utc_now()
                session.flush()
                return self._conflict_to_dict(conflict)
        except SQLAlchemyError as exc:
            logger.error("创建同步冲突失败: %s", exc)
            return None

    def list_conflicts(
        self,
        *,
        provider: str = "microsoft",
        status: str | None = "open",
    ) -> list[dict[str, Any]]:
        try:
            with self.db_base.get_session() as session:
                q = session.query(SyncConflict).filter(
                    col(SyncConflict.provider) == provider,
                    col(SyncConflict.deleted_at).is_(None),
                )
                if status:
                    q = q.filter(col(SyncConflict.status) == status)
                conflicts = q.order_by(desc(col(SyncConflict.created_at))).all()
                return [self._conflict_to_dict(conflict) for conflict in conflicts]
        except SQLAlchemyError as exc:
            logger.error("查询同步冲突失败: %s", exc)
            return []

    def resolve_conflict(self, conflict_id: int, resolution: str) -> dict[str, Any] | None:
        try:
            with self.db_base.get_session() as session:
                conflict = (
                    session.query(SyncConflict)
                    .filter(
                        col(SyncConflict.id) == conflict_id,
                        col(SyncConflict.deleted_at).is_(None),
                    )
                    .first()
                )
                if not conflict:
                    return None
                conflict.status = "resolved"
                conflict.resolution = resolution
                conflict.resolved_at = get_utc_now()
                conflict.updated_at = get_utc_now()
                session.flush()
                return self._conflict_to_dict(conflict)
        except SQLAlchemyError as exc:
            logger.error("解决同步冲突失败: %s", exc)
            return None

    @staticmethod
    def _account_to_dict(account: SyncAccount) -> dict[str, Any]:
        return {
            "id": account.id,
            "provider": account.provider,
            "display_name": account.display_name,
            "tenant_id": account.tenant_id,
            "client_id": account.client_id,
            "external_user_id": account.external_user_id,
            "scopes": account.scopes,
            "access_token": account.access_token,
            "refresh_token": account.refresh_token,
            "expires_at": account.expires_at,
            "enabled": account.enabled,
            "last_error": account.last_error,
            "created_at": account.created_at,
            "updated_at": account.updated_at,
        }

    @staticmethod
    def _entity_to_dict(entity: SyncEntity) -> dict[str, Any]:
        return {
            "id": entity.id,
            "provider": entity.provider,
            "resource_type": entity.resource_type,
            "todo_id": entity.todo_id,
            "external_id": entity.external_id,
            "parent_external_id": entity.parent_external_id,
            "etag": entity.etag,
            "change_key": entity.change_key,
            "delta_token": entity.delta_token,
            "sync_cursor": entity.sync_cursor,
            "last_synced_at": entity.last_synced_at,
            "last_write_origin": entity.last_write_origin,
            "last_local_payload_hash": entity.last_local_payload_hash,
            "last_external_payload_hash": entity.last_external_payload_hash,
            "created_at": entity.created_at,
            "updated_at": entity.updated_at,
        }

    @staticmethod
    def _run_to_dict(run: SyncRun) -> dict[str, Any]:
        return {
            "id": run.id,
            "provider": run.provider,
            "trigger": run.trigger,
            "status": run.status,
            "started_at": run.started_at,
            "finished_at": run.finished_at,
            "created_count": run.created_count,
            "updated_count": run.updated_count,
            "deleted_count": run.deleted_count,
            "conflict_count": run.conflict_count,
            "error": run.error,
            "created_at": run.created_at,
            "updated_at": run.updated_at,
        }

    @staticmethod
    def _conflict_to_dict(conflict: SyncConflict) -> dict[str, Any]:
        return {
            "id": conflict.id,
            "provider": conflict.provider,
            "resource_type": conflict.resource_type,
            "todo_id": conflict.todo_id,
            "external_id": conflict.external_id,
            "local_snapshot": _loads_json(conflict.local_snapshot),
            "remote_snapshot": _loads_json(conflict.remote_snapshot),
            "status": conflict.status,
            "resolution": conflict.resolution,
            "created_at": conflict.created_at,
            "updated_at": conflict.updated_at,
            "resolved_at": conflict.resolved_at,
        }


def _loads_json(value: str | None) -> dict[str, Any] | None:
    if not value:
        return None
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return {"raw": value}
    return parsed if isinstance(parsed, dict) else {"value": parsed}
