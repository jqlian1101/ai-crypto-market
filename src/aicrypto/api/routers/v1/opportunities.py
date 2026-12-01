"""机会列表 API（``/api/v1/opportunities``）。

机会是分析报告中的潜在交易情景（``AnalysisScenario``）的派生视图：
- 数据来源：最近 LIVE 且已发布的分析报告；
- 每份报告的每个 scenario 产出一条候选；
- 候选不代表已满足入场条件，只表示“值得追踪”（PRD 4.7.3 / 场景 C）。
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from aicrypto.api.auth import require_auth
from aicrypto.api.dependencies import RequestContext, get_request_context
from aicrypto.common.clock import now
from aicrypto.common.responses import SuccessResponse, success_payload
from aicrypto.infrastructure.database.models.report import AnalysisReportRecord
from aicrypto.infrastructure.database.session import get_db

router = APIRouter(prefix="/opportunities", dependencies=[Depends(require_auth)])


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def _opportunities_from_report(record: AnalysisReportRecord) -> list[dict[str, Any]]:
    content = record.content or {}
    scenarios = content.get("scenarios") or []
    items: list[dict[str, Any]] = []
    for index, scenario in enumerate(scenarios):
        items.append(
            {
                "opportunity_id": f"{record.analysis_id}:{index}",
                "analysis_id": record.analysis_id,
                "symbol": record.symbol,
                "market_type": record.market_type,
                "market_bias": content.get("market_bias"),
                "name": scenario.get("name"),
                "description": scenario.get("description"),
                "probability": scenario.get("probability"),
                "time_horizon": scenario.get("time_horizon"),
                "trigger_conditions": scenario.get("trigger_conditions") or [],
                "invalidation_conditions": scenario.get("invalidation_conditions") or [],
                "status": "WATCHING",
                "degraded": record.degraded,
                "published_at": _iso(record.published_at),
            }
        )
    return items


@router.get("", response_model=SuccessResponse[dict])
def list_opportunities(
    db: Annotated[Session, Depends(get_db)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
    symbol: Annotated[str | None, Query(max_length=32)] = None,
    market_type: Annotated[str | None, Query(max_length=32)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    """获取机会候选列表，按报告发布时间倒序。"""
    query = select(AnalysisReportRecord).where(
        AnalysisReportRecord.published_at.is_not(None),
        AnalysisReportRecord.analysis_mode == "LIVE",
    )
    if symbol:
        query = query.where(AnalysisReportRecord.symbol == symbol.strip().upper())
    if market_type:
        query = query.where(AnalysisReportRecord.market_type == market_type.strip().upper())

    # 只取最近的一批报告，避免历史报告无限膨胀列表
    reports = (
        db.execute(query.order_by(AnalysisReportRecord.published_at.desc()).limit(50))
        .scalars()
        .all()
    )

    items: list[dict[str, Any]] = []
    for record in reports:
        items.extend(_opportunities_from_report(record))

    total = len(items)
    page = items[offset : offset + limit]

    return success_payload(
        {"items": page, "total": total, "limit": limit, "offset": offset},
        request_id=ctx.request_id,
        trace_id=ctx.trace_id,
        generated_at=now(),
    )
