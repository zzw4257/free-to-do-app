"""Microsoft Graph API adapter for FreeTodo sync."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode

import httpx

if TYPE_CHECKING:
    from datetime import datetime

GRAPH_BASE_URL = "https://graph.microsoft.com/v1.0"
LOGIN_BASE_URL = "https://login.microsoftonline.com"
DEFAULT_SCOPES = ["offline_access", "User.Read", "Tasks.ReadWrite", "Calendars.ReadWrite"]
HTTP_NO_CONTENT = 204


class MicrosoftGraphError(RuntimeError):
    """Microsoft Graph 调用失败。"""


@dataclass(frozen=True)
class MicrosoftGraphConfig:
    tenant: str
    client_id: str
    client_secret: str | None
    redirect_uri: str
    scopes: list[str]
    timeout: float = 20.0


class MicrosoftGraphAdapter:
    """Small synchronous Microsoft Graph client.

    APScheduler and FastAPI handlers call this through the sync service. The adapter
    stays deliberately thin so tests can replace it with a fake.
    """

    def __init__(self, config: MicrosoftGraphConfig):
        self.config = config
        self.tenant = config.tenant or "common"
        self.scopes = config.scopes or DEFAULT_SCOPES

    def build_auth_url(self, state: str, redirect_uri: str | None = None) -> str:
        params = {
            "client_id": self.config.client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri or self.config.redirect_uri,
            "response_mode": "query",
            "scope": " ".join(self.scopes),
            "state": state,
        }
        return f"{LOGIN_BASE_URL}/{self.tenant}/oauth2/v2.0/authorize?{urlencode(params)}"

    def exchange_code(self, code: str, redirect_uri: str | None = None) -> dict[str, Any]:
        payload: dict[str, str] = {
            "client_id": self.config.client_id,
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri or self.config.redirect_uri,
            "scope": " ".join(self.scopes),
        }
        if self.config.client_secret:
            payload["client_secret"] = self.config.client_secret
        return self._token_request(payload)

    def refresh_token(self, refresh_token: str) -> dict[str, Any]:
        payload: dict[str, str] = {
            "client_id": self.config.client_id,
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "scope": " ".join(self.scopes),
        }
        if self.config.client_secret:
            payload["client_secret"] = self.config.client_secret
        return self._token_request(payload)

    def get_me(self, access_token: str) -> dict[str, Any]:
        return self._request("GET", "/me", access_token)

    def list_todo_lists(self, access_token: str) -> list[dict[str, Any]]:
        page = self._request("GET", "/me/todo/lists", access_token)
        values = page.get("value") if isinstance(page, dict) else None
        return [item for item in values if isinstance(item, dict)] if isinstance(values, list) else []

    def list_todo_tasks_delta(
        self,
        *,
        access_token: str,
        list_id: str,
        delta_link: str | None = None,
    ) -> tuple[list[dict[str, Any]], str | None]:
        path = f"/me/todo/lists/{list_id}/tasks/delta"
        return self._collect_delta(access_token=access_token, path=path, delta_link=delta_link)

    def create_todo_task(
        self,
        *,
        access_token: str,
        list_id: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        return self._request("POST", f"/me/todo/lists/{list_id}/tasks", access_token, json=payload)

    def update_todo_task(
        self,
        *,
        access_token: str,
        list_id: str,
        task_id: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        return self._request(
            "PATCH",
            f"/me/todo/lists/{list_id}/tasks/{task_id}",
            access_token,
            json=payload,
        )

    def delete_todo_task(self, *, access_token: str, list_id: str, task_id: str) -> None:
        self._request("DELETE", f"/me/todo/lists/{list_id}/tasks/{task_id}", access_token)

    def list_calendar_events_delta(
        self,
        *,
        access_token: str,
        calendar_id: str,
        start: datetime,
        end: datetime,
        delta_link: str | None = None,
    ) -> tuple[list[dict[str, Any]], str | None]:
        if calendar_id in ("", "primary", "default", "calendar"):
            path = "/me/calendarView/delta"
        else:
            path = f"/me/calendars/{calendar_id}/calendarView/delta"
        params = {
            "startDateTime": start.isoformat(),
            "endDateTime": end.isoformat(),
        }
        return self._collect_delta(
            access_token=access_token,
            path=path,
            params=params,
            delta_link=delta_link,
        )

    def create_calendar_event(
        self,
        *,
        access_token: str,
        calendar_id: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        path = "/me/events" if calendar_id in ("", "primary", "default", "calendar") else (
            f"/me/calendars/{calendar_id}/events"
        )
        return self._request("POST", path, access_token, json=payload)

    def update_calendar_event(
        self,
        *,
        access_token: str,
        event_id: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        return self._request("PATCH", f"/me/events/{event_id}", access_token, json=payload)

    def delete_calendar_event(self, *, access_token: str, event_id: str) -> None:
        self._request("DELETE", f"/me/events/{event_id}", access_token)

    def _collect_delta(
        self,
        *,
        access_token: str,
        path: str,
        params: dict[str, Any] | None = None,
        delta_link: str | None = None,
    ) -> tuple[list[dict[str, Any]], str | None]:
        url_or_path = delta_link or path
        collected: list[dict[str, Any]] = []
        next_params = None if delta_link else params
        delta_token = delta_link

        while url_or_path:
            page = self._request("GET", url_or_path, access_token, params=next_params)
            values = page.get("value") if isinstance(page, dict) else None
            if isinstance(values, list):
                collected.extend(item for item in values if isinstance(item, dict))
            next_link = page.get("@odata.nextLink") if isinstance(page, dict) else None
            new_delta = page.get("@odata.deltaLink") if isinstance(page, dict) else None
            if new_delta:
                delta_token = str(new_delta)
            url_or_path = str(next_link) if next_link else ""
            next_params = None

        return collected, delta_token

    def _token_request(self, payload: dict[str, str]) -> dict[str, Any]:
        url = f"{LOGIN_BASE_URL}/{self.tenant}/oauth2/v2.0/token"
        try:
            with httpx.Client(timeout=self.config.timeout) as client:
                response = client.post(url, data=payload)
        except httpx.HTTPError as exc:
            raise MicrosoftGraphError(f"Microsoft token request failed: {exc}") from exc
        return self._parse_response(response)

    def _request(
        self,
        method: str,
        path_or_url: str,
        access_token: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = path_or_url if path_or_url.startswith("https://") else f"{GRAPH_BASE_URL}{path_or_url}"
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
        }
        try:
            with httpx.Client(timeout=self.config.timeout) as client:
                response = client.request(method, url, headers=headers, params=params, json=json)
        except httpx.HTTPError as exc:
            raise MicrosoftGraphError(f"Microsoft Graph request failed: {exc}") from exc
        if response.status_code == HTTP_NO_CONTENT:
            return {}
        return self._parse_response(response)

    @staticmethod
    def _parse_response(response: httpx.Response) -> dict[str, Any]:
        if response.is_error:
            try:
                payload = response.json()
            except json.JSONDecodeError:
                payload = response.text
            raise MicrosoftGraphError(f"Microsoft Graph HTTP {response.status_code}: {payload}")
        if not response.content:
            return {}
        try:
            parsed = response.json()
        except json.JSONDecodeError as exc:
            raise MicrosoftGraphError("Microsoft Graph returned non-JSON response") from exc
        if not isinstance(parsed, dict):
            raise MicrosoftGraphError("Microsoft Graph returned unexpected response shape")
        return parsed
