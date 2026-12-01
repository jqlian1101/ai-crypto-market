"""异动事件 API（P3）。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from aicrypto.api.auth import require_auth
from aicrypto.api.dependencies import RequestContext, get_request_context
from aicrypto.common.clock import now
from aicrypto.common.errors import AICryptoError, ErrorCode
from aicrypto.common.responses import SuccessResponse, success_payload
from aicrypto.infrastructure.database.models.anomaly import AnomalyEvent
from aicrypto.infrastructure.database.session import get_db

router = APIRouter(prefix="/anomalies", dependencies=[Depends(require_auth)])


def _serialize(anom: AnomalyEvent) -> dict[str, Any]:
    return {
        "anomaly_id": anom.anomaly_event_id,
        "symbol": anom.symbol,
        "market_type": anom.market_type,
        "rule_id": anom.rule_id,
        "rule_version": anom.rule_version,
        "severity": anom.severity,
        "direction": anom.direction,
        "detected_at": anom.detected_at.isoformat(),
        "window_start": anom.window_start.isoformat(),
        "window_end": anom.window_end.isoformat(),
        "metrics": anom.metrics,
        "threshold": anom.threshold,
        "notification_status": anom.notification_status,
    }


@router.get("", response_model=SuccessResponse[dict])
def list_anomalies(
    db: Annotated[Session, Depends(get_db)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
    symbol: Annotated[str | None, Query(max_length=32)] = None,
    rule_id: Annotated[str | None, Query(max_length=64)] = None,
    severity: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    """
    获取异动事件列表。

    支持按资产、规则、严重程度筛选。
    """
    filters = []
    if symbol:
        filters.append(AnomalyEvent.symbol == symbol)
    if rule_id:
        filters.append(AnomalyEvent.rule_id == rule_id)
    if severity:
        filters.append(AnomalyEvent.severity == severity)

    total = db.execute(select(func.count()).select_from(AnomalyEvent).where(*filters)).scalar_one()
    stmt = (
        select(AnomalyEvent)
        .where(*filters)
        .order_by(desc(AnomalyEvent.detected_at))
        .offset(offset)
        .limit(limit)
    )
    anomalies = db.execute(stmt).scalars().all()

    return success_payload(
        {
            "items": [_serialize(anom) for anom in anomalies],
            "total": total,
            "limit": limit,
            "offset": offset,
        },
        request_id=ctx.request_id,
        trace_id=ctx.trace_id,
        generated_at=now(),
    )


@router.get("/{anomaly_id}", response_model=SuccessResponse[dict])
def get_anomaly_detail(
    anomaly_id: str,
    db: Annotated[Session, Depends(get_db)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
) -> dict[str, Any]:
    """
    获取单条异动详情。
    """
    stmt = select(AnomalyEvent).where(AnomalyEvent.anomaly_event_id == anomaly_id)
    anom = db.execute(stmt).scalar_one_or_none()
    if anom is None:
        raise AICryptoError(ErrorCode.COMMON_NOT_FOUND, message=f"Anomaly {anomaly_id} not found")

    data = _serialize(anom)
    data["fingerprint"] = anom.fingerprint
    data["revision"] = anom.revision
    data["revision_reason"] = anom.revision_reason
    data["llm_interpretation_id"] = anom.llm_interpretation_id
    data["market_snapshot_id"] = anom.market_snapshot_id

    return success_payload(
        data,
        request_id=ctx.request_id,
        trace_id=ctx.trace_id,
        generated_at=now(),
    )
