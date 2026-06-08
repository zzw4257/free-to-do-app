"""同步模块 API schema。"""

from __future__ import annotations

from datetime import datetime  # noqa: TC003
from typing import Any

from pydantic import BaseModel, Field


class SyncAuthUrlRequest(BaseModel):
    """生成 Microsoft OAuth 授权 URL。"""

    redirect_uri: str | None = Field(None, description="覆盖配置中的 redirect_uri")


class SyncAuthUrlResponse(BaseModel):
    """Microsoft OAuth 授权 URL 响应。"""

    auth_url: str
    state: str
    scopes: list[str]


class SyncCallbackResponse(BaseModel):
    """OAuth 回调处理结果。"""

    success: bool
    message: str
    authorized: bool


class SyncAccountStatus(BaseModel):
    """外部账户授权状态。"""

    provider: str
    authorized: bool
    enabled: bool = False
    display_name: str | None = None
    scopes: list[str] = Field(default_factory=list)
    expires_at: datetime | None = None
    last_error: str | None = None


class SyncRunResponse(BaseModel):
    """同步运行记录。"""

    id: int
    provider: str
    trigger: str
    status: str
    started_at: datetime
    finished_at: datetime | None = None
    created_count: int = 0
    updated_count: int = 0
    deleted_count: int = 0
    conflict_count: int = 0
    error: str | None = None


class SyncStatusResponse(BaseModel):
    """同步模块总状态。"""

    server_url: str
    identity: str
    job_enabled: bool
    job_interval_seconds: int
    microsoft: SyncAccountStatus
    last_run: SyncRunResponse | None = None
    open_conflicts: int = 0
    todo_list_id: str
    calendar_id: str
    last_error: str | None = None


class SyncRunRequest(BaseModel):
    """手动同步请求。"""

    provider: str = Field("microsoft", description="同步供应商")
    force: bool = Field(False, description="保留字段；v1 不静默覆盖冲突")


class SyncConflictResponse(BaseModel):
    """同步冲突响应。"""

    id: int
    provider: str
    resource_type: str
    todo_id: int | None = None
    external_id: str | None = None
    local_snapshot: dict[str, Any] | None = None
    remote_snapshot: dict[str, Any] | None = None
    status: str
    resolution: str | None = None
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None = None


class SyncConflictListResponse(BaseModel):
    """冲突列表响应。"""

    total: int
    conflicts: list[SyncConflictResponse]


class SyncConflictResolveRequest(BaseModel):
    """冲突解决请求。"""

    resolution: str = Field(..., description="local_wins / remote_wins / ignored")
