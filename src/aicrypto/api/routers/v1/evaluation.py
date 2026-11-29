"""评估与预测 API（P7）。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from aicrypto.api.auth import require_auth
from aicrypto.api.dependencies import RequestContext, get_request_context
from aicrypto.common.clock import now
from aicrypto.common.responses import SuccessResponse, success_payload
from aicrypto.infrastructure.database.session import get_db
from aicrypto.services.evaluation_api import EvaluationApiService

router = APIRouter(prefix="/evaluation", dependencies=[Depends(require_auth)])


# ============================================================================
# 预测准确率排行
# ============================================================================


@router.get("/accuracy-ranking", response_model=SuccessResponse[list[dict]])
def get_prediction_accuracy_ranking(
    db: Annotated[Session, Depends(get_db)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    window_days: Annotated[int, Query(ge=1, le=90)] = 7,
) -> dict[str, Any]:
    """
    获取预测准确率排行。
    
    按 Agent 分组，计算准确率，按准确率降序排列。
    """
    items = EvaluationApiService.get_prediction_accuracy_ranking(
        db, limit=limit, window_days=window_days
    )
    data = [item.to_dict() for item in items]
    return success_payload(
        data, request_id=ctx.request_id, trace_id=ctx.trace_id, generated_at=now()
    )


# ============================================================================
# Brier Score 时间序列
# ============================================================================


@router.get("/brier-timeseries", response_model=SuccessResponse[list[dict]])
def get_brier_score_timeseries(
    agent_id: Annotated[str, Query(min_length=1, max_length=64)],
    db: Annotated[Session, Depends(get_db)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
    interval_hours: Annotated[int, Query(ge=1, le=24)] = 1,
    lookback_days: Annotated[int, Query(ge=1, le=90)] = 7,
) -> dict[str, Any]:
    """
    获取 Agent 的 Brier Score 时间序列。
    
    按指定时间间隔聚合，计算平均 Brier Score。
    """
    points = EvaluationApiService.get_brier_score_timeseries(
        db,
        agent_id=agent_id,
        interval_hours=interval_hours,
        lookback_days=lookback_days,
    )
    data = [point.to_dict() for point in points]
    return success_payload(
        data, request_id=ctx.request_id, trace_id=ctx.trace_id, generated_at=now()
    )


# ============================================================================
# 规则有效性排名
# ============================================================================


@router.get("/rule-effectiveness", response_model=SuccessResponse[list[dict]])
def get_rule_effectiveness_ranking(
    db: Annotated[Session, Depends(get_db)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    window_days: Annotated[int, Query(ge=1, le=90)] = 7,
) -> dict[str, Any]:
    """
    获取规则有效性排名。
    
    从 anomaly_evaluations 表聚合，按准确率排序。
    """
    items = EvaluationApiService.get_rule_effectiveness_ranking(
        db, limit=limit, window_days=window_days
    )
    data = [item.to_dict() for item in items]
    return success_payload(
        data, request_id=ctx.request_id, trace_id=ctx.trace_id, generated_at=now()
    )


# ============================================================================
# 资产表现热力图
# ============================================================================


@router.get("/asset-heatmap", response_model=SuccessResponse[dict])
def get_asset_performance_heatmap(
    db: Annotated[Session, Depends(get_db)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
    window_days: Annotated[int, Query(ge=1, le=90)] = 7,
) -> dict[str, Any]:
    """
    获取资产表现热力图数据。
    
    按资产分组，计算准确率，用于热力图展示。
    """
    heatmap_data = EvaluationApiService.get_asset_performance_heatmap(
        db, window_days=window_days
    )
    return success_payload(
        heatmap_data,
        request_id=ctx.request_id,
        trace_id=ctx.trace_id,
        generated_at=now(),
    )


# ============================================================================
# 评估系统总体统计
# ============================================================================


@router.get("/summary", response_model=SuccessResponse[dict])
def get_evaluation_summary(
    db: Annotated[Session, Depends(get_db)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
) -> dict[str, Any]:
    """
    获取评估系统总体统计。
    
    包含：总预测数、已评估数、待评估数、准确率平均值、Brier 平均值、最后评估时刻等。
    """
    summary = EvaluationApiService.get_evaluation_summary(db)
    return success_payload(
        summary,
        request_id=ctx.request_id,
        trace_id=ctx.trace_id,
        generated_at=now(),
    )
