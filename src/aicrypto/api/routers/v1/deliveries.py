"""通知投递记录 API（P6）。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from aicrypto.api.auth import require_auth
from aicrypto.api.dependencies import RequestContext, get_request_context
from aicrypto.common.clock import now
from aicrypto.common.responses import SuccessResponse, success_payload
from aicrypto.infrastructure.database.models.notification import NotificationEvent
from aicrypto.infrastructure.database.session import get_db

router = APIRouter(prefix="/notifications/deliveries", dependencies=[Depends(require_auth)])


@router.get("", response_model=SuccessResponse[dict])
def list_notification_deliveries(
    db: Annotated[Session, Depends(get_db)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
    event_type: Annotated[str | None, Query()] = None,
    channel: Annotated[str | None, Query()] = None,
    status: Annotated[str | None, Query()] = None,
    severity: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    """
    获取通知投递记录列表。

    支持按事件类型、渠道、状态、严重程度筛选。
    """
    stmt = select(NotificationEvent).order_by(desc(NotificationEvent.created_at))

    if event_type:
        stmt = stmt.where(NotificationEvent.event_type == event_type)
    if channel:
        stmt = stmt.where(NotificationEvent.channel == channel)
    if status:
        stmt = stmt.where(NotificationEvent.delivery_status == status)
    if severity:
        stmt = stmt.where(NotificationEvent.severity == severity)

    # 总数
    total = db.query(NotificationEvent).count()
    if event_type:
        total = (
            db.query(NotificationEvent).filter(NotificationEvent.event_type == event_type).count()
        )
    if channel:
        total = db.query(NotificationEvent).filter(NotificationEvent.channel == channel).count()
    if status:
        total = (
            db.query(NotificationEvent).filter(NotificationEvent.delivery_status == status).count()
        )
    if severity:
        total = db.query(NotificationEvent).filter(NotificationEvent.severity == severity).count()

    # 分页
    stmt = stmt.offset(offset).limit(limit)
    events = db.execute(stmt).scalars().all()

    # 转换为字典
    items = []
    for event in events:
        item = {
            "notification_event_id": event.notification_event_id,
            "event_type": event.event_type,
            "severity": event.severity,
            "channel": event.channel,
            "delivery_status": event.delivery_status,
            "created_at": event.created_at.isoformat(),
            "latency_ms": event.latency_ms,
            "retry_count": event.retry_count,
        }
        items.append(item)

    return success_payload(
        {
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
        },
        request_id=ctx.request_id,
        trace_id=ctx.trace_id,
        generated_at=now(),
    )


@router.get("/{notification_event_id}", response_model=SuccessResponse[dict])
def get_notification_delivery_detail(
    notification_event_id: str,
    db: Annotated[Session, Depends(get_db)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
) -> dict[str, Any]:
    """
    获取单条通知投递的详情。
    """
    stmt = select(NotificationEvent).where(
        NotificationEvent.notification_event_id == notification_event_id
    )
    event = db.execute(stmt).scalar_one_or_none()
    if not event:
        from aicrypto.common.errors import AICryptoError, ErrorCode

        raise AICryptoError(
            ErrorCode.COMMON_NOT_FOUND,
            message=f"NotificationEvent {notification_event_id} not found",
        )

    data = {
        "notification_event_id": event.notification_event_id,
        "event_type": event.event_type,
        "severity": event.severity,
        "channel": event.channel,
        "rendered_type": event.rendered_type,
        "delivery_status": event.delivery_status,
        "response_code": event.response_code,
        "response_body": event.response_body,
        "latency_ms": event.latency_ms,
        "retry_count": event.retry_count,
        "created_at": event.created_at.isoformat(),
        "is_test": event.is_test,
        "is_backfill": event.is_backfill,
    }

    return success_payload(
        data,
        request_id=ctx.request_id,
        trace_id=ctx.trace_id,
        generated_at=now(),
    )
