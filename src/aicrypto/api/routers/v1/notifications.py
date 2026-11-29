"""推送测试接口（PRD 15.7）。

- ``channel`` 必填，缺失返回 400 ``NOTIFY_CHANNEL_REQUIRED``；
- 当前仅实现 ``feishu``；其余渠道返回 400 ``NOTIFY_CHANNEL_UNSUPPORTED``，不静默降级。
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from aicrypto.api.auth import require_auth
from aicrypto.api.dependencies import RequestContext, get_request_context
from aicrypto.common.clock import now
from aicrypto.common.errors import AICryptoError, ErrorCode
from aicrypto.common.responses import success_payload
from aicrypto.config.settings import get_settings
from aicrypto.infrastructure.cache import get_redis
from aicrypto.infrastructure.database.models.notification import NotificationPreferences
from aicrypto.infrastructure.database.session import get_db
from aicrypto.infrastructure.notifications import feishu
from aicrypto.infrastructure.notifications.service import deliver_test

router = APIRouter(prefix="/notifications", dependencies=[Depends(require_auth)])

SUPPORTED_CHANNELS = {feishu.CHANNEL}

_PREFERENCES_ID = "default"


@router.get("/preferences", summary="推送偏好")
def get_notification_preferences(
    db: Annotated[Session, Depends(get_db)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
) -> dict[str, Any]:
    row = db.get(NotificationPreferences, _PREFERENCES_ID)
    if row is None:
        # 单行表尚未初始化时返回默认值，与表的 server_default 保持一致
        data: dict[str, Any] = {
            "daily_quota": 60,
            "quiet_hours": "00:00-07:00",
            "critical_bypass_quiet": False,
            "channel_enabled": {"feishu": True},
            "delivery_mode": "broadcast",
            "rules": {},
            "updated_at": None,
        }
    else:
        data = {
            "daily_quota": row.daily_quota,
            "quiet_hours": row.quiet_hours,
            "critical_bypass_quiet": row.critical_bypass_quiet,
            "channel_enabled": row.channel_enabled,
            "delivery_mode": row.delivery_mode,
            "rules": row.rules,
            "updated_at": row.updated_at.isoformat(),
        }
    return success_payload(
        data, request_id=ctx.request_id, trace_id=ctx.trace_id, generated_at=now()
    )


@router.post("/test", summary="发送推送测试消息")
async def send_test_notification(
    db: Annotated[Session, Depends(get_db)],
    channel: Annotated[str | None, Query(description="渠道，当前支持 feishu")] = None,
) -> dict[str, Any]:
    if not channel:
        raise AICryptoError(ErrorCode.NOTIFY_CHANNEL_REQUIRED)
    if channel not in SUPPORTED_CHANNELS:
        raise AICryptoError(
            ErrorCode.NOTIFY_CHANNEL_UNKNOWN,
            message=f"渠道 {channel} 尚未实现",
            details={"channel": channel},
        )

    settings = get_settings()
    redis = get_redis(settings)
    outcome = await deliver_test(db, redis, settings=settings)
    db.commit()

    return {
        "status": outcome.status,
        "notification_event_id": outcome.notification_event_id,
        "error": outcome.error,
    }


__all__ = ["router"]
