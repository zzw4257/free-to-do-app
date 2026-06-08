"""Microsoft Graph 同步路由。"""

from __future__ import annotations

from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse

from lifetrace.schemas.sync import (
    SyncAuthUrlRequest,
    SyncAuthUrlResponse,
    SyncCallbackResponse,
    SyncConflictListResponse,
    SyncConflictResolveRequest,
    SyncConflictResponse,
    SyncRunRequest,
    SyncRunResponse,
    SyncStatusResponse,
)
from lifetrace.services.sync_service import SyncService

router = APIRouter(prefix="/api/sync", tags=["sync"])


@router.get("/status", response_model=SyncStatusResponse)
async def get_sync_status():
    """获取同步状态。"""
    return SyncService().get_status()


@router.post("/microsoft/auth-url", response_model=SyncAuthUrlResponse)
async def create_microsoft_auth_url(request: SyncAuthUrlRequest | None = None):
    """生成 Microsoft OAuth 授权 URL。"""
    return SyncService().build_auth_url(redirect_uri=request.redirect_uri if request else None)


@router.get("/microsoft/callback", response_model=SyncCallbackResponse)
async def microsoft_oauth_callback(
    code: str = Query(...),
    state: str | None = Query(None),
    redirect_uri: str | None = Query(None),
):
    """Microsoft OAuth 回调。"""
    return SyncService().handle_callback(code=code, state=state, redirect_uri=redirect_uri)


@router.get("/microsoft/callback/html", response_class=HTMLResponse)
async def microsoft_oauth_callback_html(
    code: str = Query(...),
    state: str | None = Query(None),
    redirect_uri: str | None = Query(None),
):
    """Microsoft OAuth 回调的浏览器友好页面。"""
    result = SyncService().handle_callback(code=code, state=state, redirect_uri=redirect_uri)
    title = "FreeTodo Microsoft authorization"
    return HTMLResponse(
        f"""<!doctype html>
<html lang="en">
  <head><meta charset="utf-8"><title>{title}</title></head>
  <body style="font-family: system-ui, sans-serif; padding: 32px;">
    <h1>{title}</h1>
    <p>{result.message}</p>
    <p>You can close this tab and return to FreeTodo.</p>
  </body>
</html>"""
    )


@router.post("/run", response_model=SyncRunResponse)
async def run_sync(request: SyncRunRequest | None = None):
    """手动触发同步。"""
    payload = request or SyncRunRequest()
    return SyncService().run_sync(trigger="manual", provider=payload.provider)


@router.get("/conflicts", response_model=SyncConflictListResponse)
async def list_sync_conflicts(status: str | None = Query("open")):
    """获取同步冲突列表。"""
    return SyncService().list_conflicts(status=status)


@router.post("/conflicts/{conflict_id}/resolve", response_model=SyncConflictResponse)
async def resolve_sync_conflict(conflict_id: int, request: SyncConflictResolveRequest):
    """标记同步冲突已处理。"""
    return SyncService().resolve_conflict(conflict_id, request.resolution)

