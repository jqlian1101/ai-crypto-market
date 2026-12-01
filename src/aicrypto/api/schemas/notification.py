"""推送偏好 HTTP 契约（PRD 22.4.4.2 / 30.7）。

写入模型采用**部分更新**语义：字段缺省表示「不修改」，
显式传 ``null`` 表示非法（偏好项均有默认值，不存在「未设置」）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

DeliveryMode = Literal["broadcast", "first_success", "severity_routing"]

#: 免打扰时段 ``HH:MM-HH:MM``（与 ``Settings.NOTIFY_QUIET_HOURS`` 同格式）。
QUIET_HOURS_PATTERN = r"^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$"


class NotificationPreferencesPayload(BaseModel):
    """偏好读模型。"""

    daily_quota: int
    quiet_hours: str
    critical_bypass_quiet: bool
    channel_enabled: dict[str, bool]
    delivery_mode: DeliveryMode
    rules: dict[str, Any]
    updated_at: datetime | None


class NotificationPreferencesUpdate(BaseModel):
    """偏好部分更新模型。

    只校验**结构**；渠道名与 ``delivery_mode`` 的合法集合由路由层按
    ``models.notification`` 的常量校验，避免两处枚举定义漂移。
    """

    model_config = ConfigDict(extra="forbid")

    daily_quota: int | None = Field(default=None, ge=0, le=10_000)
    quiet_hours: str | None = Field(default=None, pattern=QUIET_HOURS_PATTERN)
    critical_bypass_quiet: bool | None = None
    channel_enabled: dict[str, bool] | None = None
    delivery_mode: str | None = None
    rules: dict[str, Any] | None = None

    @field_validator("channel_enabled")
    @classmethod
    def _check_channel_map(cls, value: dict[str, bool] | None) -> dict[str, bool] | None:
        if value is None:
            return None
        if not value:
            raise ValueError("channel_enabled 不能为空")
        return value


__all__ = [
    "DeliveryMode",
    "NotificationPreferencesPayload",
    "NotificationPreferencesUpdate",
]
