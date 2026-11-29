"""异动事件 API（P3）。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, desc
from sqlalchemy.orm import Session

from aicrypto.api.auth import require_auth
from aicrypto.api.dependencies import RequestContext, get_request_context
from aicrypto.common.clock import now
from aicrypto.common.responses import SuccessResponse, success_payload
from aicrypto.infrastructure.database.session import get_db
from aicrypto.infrastructure.database.models.anomaly import AnomalyEvent

router = APIRouter(prefix="/anomalies", dependencies=[Depends(require_auth)])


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
    stmt = select(AnomalyEvent).order_by(desc(AnomalyEvent.triggered_at))
    
    if symbol:
        stmt = stmt.where(AnomalyEvent.symbol == symbol)
    if rule_id:
        stmt = stmt.where(AnomalyEvent.rule_id == rule_id)
    if severity:
        stmt = stmt.where(AnomalyEvent.severity == severity)
    
    # 总数
    total = db.execute(select(AnomalyEvent)).scalar() or 0
    if symbol:
        total = db.query(AnomalyEvent).filter(AnomalyEvent.symbol == symbol).count()
    if rule_id:
        total = db.query(AnomalyEvent).filter(AnomalyEvent.rule_id == rule_id).count()
    if severity:
        total = db.query(AnomalyEvent).filter(AnomalyEvent.severity == severity).count()
    
    # 分页
    stmt = stmt.offset(offset).limit(limit)
    anomalies = db.execute(stmt).scalars().all()
    
    # 转换为字典
    items = []
    for anom in anomalies:
        item = {
            "anomaly_id": anom.anomaly_id,
            "symbol": anom.symbol,
            "market_type": anom.market_type,
            "rule_id": anom.rule_id,
            "severity": anom.severity,
            "triggered_at": anom.triggered_at.isoformat(),
            "value": float(anom.value) if anom.value else None,
            "threshold": float(anom.threshold) if anom.threshold else None,
            "description": anom.description,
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


@router.get("/{anomaly_id}", response_model=SuccessResponse[dict])
def get_anomaly_detail(
    anomaly_id: str,
    db: Annotated[Session, Depends(get_db)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
) -> dict[str, Any]:
    """
    获取单条异动详情。
    """
    stmt = select(AnomalyEvent).where(AnomalyEvent.anomaly_id == anomaly_id)
    anom = db.execute(stmt).scalar_one_or_none()
    if not anom:
        from aicrypto.common.errors import AICryptoError, ErrorCode
        raise AICryptoError(ErrorCode.NOT_FOUND, message=f"Anomaly {anomaly_id} not found")
    
    data = {
        "anomaly_id": anom.anomaly_id,
        "symbol": anom.symbol,
        "market_type": anom.market_type,
        "rule_id": anom.rule_id,
        "severity": anom.severity,
        "triggered_at": anom.triggered_at.isoformat(),
        "value": float(anom.value) if anom.value else None,
        "threshold": float(anom.threshold) if anom.threshold else None,
        "description": anom.description,
        "metadata": anom.metadata,
        "created_at": anom.created_at.isoformat(),
    }
    
    return success_payload(
        data,
        request_id=ctx.request_id,
        trace_id=ctx.trace_id,
        generated_at=now(),
    )
