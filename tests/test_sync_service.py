from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException

from lifetrace.services.sync_service import SyncService

HTTP_BAD_REQUEST = 400
HTTP_CONFLICT = 409


class FakeSyncManager:
    def __init__(self, account):
        self.account = account
        self.saved = []
        self.error = None

    def get_account(self, provider="microsoft"):
        _ = provider
        return self.account

    def upsert_account(self, provider="microsoft", **kwargs):
        self.saved.append((provider, kwargs))
        self.account = {**(self.account or {}), **kwargs}
        return self.account

    def update_account_error(self, provider, error):
        self.error = (provider, error)


class FakeAdapter:
    def __init__(self):
        self.refresh_calls = 0

    def refresh_token(self, refresh_token):
        _ = refresh_token
        self.refresh_calls += 1
        return {
            "access_token": "new-access",
            "refresh_token": "new-refresh",
            "expires_in": 3600,
            "scope": "offline_access User.Read Tasks.ReadWrite Calendars.ReadWrite",
        }


def test_ensure_access_token_reuses_valid_token(monkeypatch) -> None:
    fake_mgr = FakeSyncManager(
        {
            "access_token": "valid-access",
            "refresh_token": "refresh",
            "expires_at": datetime.now(UTC) + timedelta(hours=1),
        }
    )
    adapter = FakeAdapter()
    monkeypatch.setattr("lifetrace.services.sync_service.sync_mgr", fake_mgr)

    token = SyncService(graph_adapter=adapter)._ensure_access_token()

    assert token == "valid-access"
    assert adapter.refresh_calls == 0


def test_ensure_access_token_refreshes_expired_token(monkeypatch) -> None:
    fake_mgr = FakeSyncManager(
        {
            "access_token": "old-access",
            "refresh_token": "refresh",
            "expires_at": datetime.now(UTC) - timedelta(minutes=1),
        }
    )
    adapter = FakeAdapter()
    monkeypatch.setattr("lifetrace.services.sync_service.sync_mgr", fake_mgr)

    token = SyncService(graph_adapter=adapter)._ensure_access_token()

    assert token == "new-access"
    assert adapter.refresh_calls == 1
    assert fake_mgr.account["refresh_token"] == "new-refresh"


def test_ensure_access_token_requires_authorization(monkeypatch) -> None:
    monkeypatch.setattr("lifetrace.services.sync_service.sync_mgr", FakeSyncManager(None))

    with pytest.raises(HTTPException) as exc:
        SyncService(graph_adapter=FakeAdapter())._ensure_access_token()

    assert exc.value.status_code == HTTP_CONFLICT


def test_resolve_conflict_validates_resolution() -> None:
    with pytest.raises(HTTPException) as exc:
        SyncService(graph_adapter=FakeAdapter()).resolve_conflict(1, "overwrite")

    assert exc.value.status_code == HTTP_BAD_REQUEST
