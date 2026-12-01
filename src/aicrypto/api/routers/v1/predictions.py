"""预测管理 API（P7）。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from aicrypto.api.auth import require_auth
from aicrypto.api.dependencies import RequestContext, get_request_context
from aicrypto.common.clock import now
from aicrypto.common.responses import SuccessResponse, success_payload
from aicrypto.infrastructure.database.models.evaluation import (
    Prediction,
    PredictionEvaluation,
)
from aicrypto.infrastructure.database.session import get_db

router = APIRouter(prefix="/predictions", dependencies=[Depends(require_auth)])


@router.get("", response_model=SuccessResponse[dict])
def list_predictions(
    db: Annotated[Session, Depends(get_db)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
    symbol: Annotated[str | None, Query(max_length=32)] = None,
    market_type: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    """
    获取预测列表。

    支持按资产、市场类型筛选。
    """
    stmt = select(Prediction).order_by(desc(Prediction.published_at))

    if symbol:
        stmt = stmt.where(Prediction.symbol == symbol)
    if market_type:
        stmt = stmt.where(Prediction.market_type == market_type)

    # 总数
    count_stmt = select(Prediction)
    if symbol:
        count_stmt = count_stmt.where(Prediction.symbol == symbol)
    if market_type:
        count_stmt = count_stmt.where(Prediction.market_type == market_type)
    total = (
        db.query(Prediction)
        .filter(
            *([Prediction.symbol == symbol] if symbol else []),
            *([Prediction.market_type == market_type] if market_type else []),
        )
        .count()
    )

    # 分页
    stmt = stmt.offset(offset).limit(limit)
    predictions = db.execute(stmt).scalars().all()

    # 转换为字典
    items = []
    for pred in predictions:
        item = {
            "prediction_id": pred.prediction_id,
            "symbol": pred.symbol,
            "market_type": pred.market_type,
            "direction": pred.direction,
            "confidence": float(pred.confidence) if pred.confidence else None,
            "published_at": pred.published_at.isoformat(),
            "expiry_at": pred.expiry_at.isoformat(),
            "is_expired": pred.is_expired,
            "evaluation_status": pred.evaluation_status,
            "price_target": float(pred.price_target) if pred.price_target else None,
            "price_interval_lower": float(pred.price_interval_lower)
            if pred.price_interval_lower
            else None,
            "price_interval_upper": float(pred.price_interval_upper)
            if pred.price_interval_upper
            else None,
            "reference_price": float(pred.reference_price) if pred.reference_price else None,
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


@router.get("/{prediction_id}", response_model=SuccessResponse[dict])
def get_prediction_detail(
    prediction_id: str,
    db: Annotated[Session, Depends(get_db)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
) -> dict[str, Any]:
    """
    获取单条预测详情及其评估结果。
    """
    # 获取预测
    stmt = select(Prediction).where(Prediction.prediction_id == prediction_id)
    pred = db.execute(stmt).scalar_one_or_none()
    if not pred:
        from aicrypto.common.errors import AICryptoError, ErrorCode

        raise AICryptoError(
            ErrorCode.COMMON_NOT_FOUND, message=f"Prediction {prediction_id} not found"
        )

    # 获取评估结果
    eval_stmt = select(PredictionEvaluation).where(
        PredictionEvaluation.prediction_id == prediction_id
    )
    evaluation = db.execute(eval_stmt).scalar_one_or_none()

    data = {
        "prediction": {
            "prediction_id": pred.prediction_id,
            "analysis_run_id": pred.analysis_run_id,
            "symbol": pred.symbol,
            "market_type": pred.market_type,
            "direction": pred.direction,
            "confidence": float(pred.confidence) if pred.confidence else None,
            "probability_up": float(pred.probability_up) if pred.probability_up else None,
            "probability_down": float(pred.probability_down) if pred.probability_down else None,
            "probability_flat": float(pred.probability_flat) if pred.probability_flat else None,
            "price_target": float(pred.price_target) if pred.price_target else None,
            "price_interval_lower": float(pred.price_interval_lower)
            if pred.price_interval_lower
            else None,
            "price_interval_upper": float(pred.price_interval_upper)
            if pred.price_interval_upper
            else None,
            "reference_price": float(pred.reference_price) if pred.reference_price else None,
            "published_at": pred.published_at.isoformat(),
            "expiry_at": pred.expiry_at.isoformat(),
            "is_expired": pred.is_expired,
            "evaluation_status": pred.evaluation_status,
            "evaluation_skip_reason": pred.evaluation_skip_reason,
        },
        "evaluation": None,
    }

    if evaluation:
        data["evaluation"] = {
            "evaluation_id": evaluation.evaluation_id,
            "evaluated_at": evaluation.evaluated_at.isoformat(),
            "direction_actual_label": evaluation.direction_actual_label,
            "direction_predicted": evaluation.direction_predicted,
            "direction_is_correct": evaluation.direction_is_correct,
            "return_pct": float(evaluation.return_pct) if evaluation.return_pct else None,
            "brier_score": float(evaluation.brier_score) if evaluation.brier_score else None,
            "brier_is_valid": evaluation.brier_is_valid,
            "interval_is_hit": evaluation.interval_is_hit,
            "interval_width_pct": float(evaluation.interval_width_pct)
            if evaluation.interval_width_pct
            else None,
            "mfe_pct": float(evaluation.mfe_pct) if evaluation.mfe_pct else None,
            "mae_pct": float(evaluation.mae_pct) if evaluation.mae_pct else None,
            "price_error_mae": float(evaluation.price_error_mae)
            if evaluation.price_error_mae
            else None,
            "price_error_mape": float(evaluation.price_error_mape)
            if evaluation.price_error_mape
            else None,
            "is_valid": evaluation.is_valid,
            "skip_reason": evaluation.skip_reason,
        }

    return success_payload(
        data,
        request_id=ctx.request_id,
        trace_id=ctx.trace_id,
        generated_at=now(),
    )
