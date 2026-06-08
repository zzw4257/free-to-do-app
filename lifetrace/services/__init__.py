"""服务层 - 业务逻辑服务。

避免在导入任意 `lifetrace.services.*` 子模块时初始化 LLM / 数据库。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

__all__ = ["ConfigService"]

if TYPE_CHECKING:
    from lifetrace.services.config_service import ConfigService


def __getattr__(name: str):
    if name == "ConfigService":
        from lifetrace.services.config_service import ConfigService  # noqa: PLC0415

        return ConfigService
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
