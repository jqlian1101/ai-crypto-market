"""推送测试接口（PRD 15.7）。

- ``channel`` 必填，缺失返回 400 ``NOTIFY_CHANNEL_REQUIRED``；
- 当前仅实现 ``feishu``；其余渠道返回 400 ``NOTIFY_CHANNEL_UNSUPPORTED``，不静默降级。
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from aicrypto.api.auth import require_auth
from aicrypto.api.dependencies import RequestContext, get_request_context
from aicrypto.api.schemas.notification import NotificationPreferencesUpdate
from aicrypto.common.clock import now
from aicrypto.common.errors import AICryptoError, ErrorCode
from aicrypto.common.responses import SuccessResponse, success_payload
from aicrypto.config.settings import get_settings
from aicrypto.infrastructure.cache import get_redis
from aicrypto.infrastructure.database.models.notification import (
    NOTIFICATION_DELIVERY_MODES,
    NotificationDeadLetter,
    NotificationPreferences,
)
from aicrypto.infrastructure.database.session import get_db
from aicrypto.infrastructure.notifications import feishu
from aicrypto.infrastructure.notifications.service import deliver_test
from aicrypto.services.notification_dispatch import replay_dead_letter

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


@router.put("/preferences", summary="更新推送偏好（部分更新）")
def update_notification_preferences(
    body: NotificationPreferencesUpdate,
    db: Annotated[Session, Depends(get_db)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
) -> dict[str, Any]:
    """部分更新全局推送偏好。未传字段保持原值。

    渠道名仅允许已实现的渠道（当前 ``feishu``），模式仅允许
    ``NOTIFICATION_DELIVERY_MODES`` 中的值，非法值返回 400，不静默降级。
    """
    if body.channel_enabled is not None:
        unknown = sorted(set(body.channel_enabled) - SUPPORTED_CHANNELS)
        if unknown:
            raise AICryptoError(
                ErrorCode.NOTIFY_CHANNEL_UNKNOWN,
                message=f"未知或未实现的渠道: {', '.join(unknown)}",
                details={"channels": unknown, "allowed": sorted(SUPPORTED_CHANNELS)},
            )
    if body.delivery_mode is not None and body.delivery_mode not in NOTIFICATION_DELIVERY_MODES:
        raise AICryptoError(
            ErrorCode.COMMON_VALIDATION_FAILED,
            message="delivery_mode 非法",
            details={
                "delivery_mode": body.delivery_mode,
                "allowed": list(NOTIFICATION_DELIVERY_MODES),
            },
        )

    row = db.get(NotificationPreferences, _PREFERENCES_ID)
    if row is None:
        row = NotificationPreferences(
            id=_PREFERENCES_ID,
            daily_quota=60,
            quiet_hours="00:00-07:00",
            critical_bypass_quiet=False,
            channel_enabled={"feishu": True},
            delivery_mode="broadcast",
            rules={},
            created_at=now(),
            updated_at=now(),
        )
        db.add(row)

    changes = body.model_dump(exclude_unset=True)
    for field, value in changes.items():
        if value is not None:
            setattr(row, field, value)
    row.updated_at = now()
    db.flush()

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


@router.get("/dead-letters", summary="死信列表")
def list_dead_letters(
    db: Annotated[Session, Depends(get_db)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
    unresolved_only: bool = Query(default=True),
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict[str, Any]:
    stmt = select(NotificationDeadLetter).order_by(desc(NotificationDeadLetter.created_at))
    if unresolved_only:
        stmt = stmt.where(NotificationDeadLetter.resolved_at.is_(None))
    rows = db.execute(stmt.limit(limit)).scalars().all()
    items = [
        {
            "dead_letter_id": row.dead_letter_id,
            "notification_event_id": row.notification_event_id,
            "channel": row.channel,
            "reason": row.reason,
            "retryable": row.retryable,
            "created_at": row.created_at.isoformat(),
            "resolved_at": row.resolved_at.isoformat() if row.resolved_at else None,
            "resolution": row.resolution,
        }
        for row in rows
    ]
    return success_payload(
        {"items": items},
        request_id=ctx.request_id,
        trace_id=ctx.trace_id,
        generated_at=now(),
    )


@router.post(
    "/dead-letters/{dead_letter_id}/redrive",
    summary="死信重发",
    response_model=SuccessResponse[dict],
)
async def redrive_dead_letter(
    dead_letter_id: str,
    db: Annotated[Session, Depends(get_db)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
) -> dict[str, Any]:
    """重放一条死信。

    ``payload_ref`` 只存摘要，重放依赖关联的异动事件重新渲染；
    无关联事件的死信返回 ``UNREPLAYABLE``，不会假装重发成功。
    """
    settings = get_settings()
    redis = get_redis(settings)
    result = await replay_dead_letter(db, redis, dead_letter_id, settings=settings)
    if result == "NOT_FOUND":
        raise AICryptoError(
            ErrorCode.COMMON_NOT_FOUND,
            message=f"死信 {dead_letter_id} 不存在",
        )
    return success_payload(
        {"dead_letter_id": dead_letter_id, "result": result},
        request_id=ctx.request_id,
        trace_id=ctx.trace_id,
        generated_at=now(),
    )


@router.post("/test", summary="发送推送测试消息", response_model=SuccessResponse[dict])
async def send_test_notification(
    db: Annotated[Session, Depends(get_db)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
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

    return success_payload(
        {
            "status": outcome.status,
            "notification_event_id": outcome.notification_event_id,
            "error": outcome.error,
        },
        request_id=ctx.request_id,
        trace_id=ctx.trace_id,
        generated_at=now(),
    )


__all__ = ["router"]
