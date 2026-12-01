"""
评估聚合器：将 5 个独立的评估指标组装为完整的预测评估管道

职责：
1. 从数据库获取预测 + OHLC 数据
2. 调用 5 个评估函数
3. 聚合结果为 PredictionEvaluation 对象
4. 处理缺失/失效情况
"""

from dataclasses import dataclass, field
from datetime import datetime as dt
from decimal import Decimal

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from aicrypto.common.clock import now as clock_now
from aicrypto.domain.evaluation.evaluation_spec import (
    DirectionLabel,
    EvaluationSkipReason,
    PredictionDirection,
)
from aicrypto.infrastructure.database.models.evaluation import Prediction
from aicrypto.infrastructure.database.models.market import MarketCandle
from aicrypto.infrastructure.logging import get_logger
from aicrypto.services.evaluation_engine import (
    assess_direction,
    assess_interval_coverage,
    calculate_brier_score,
    calculate_mfe_mae,
    calculate_price_errors,
)

logger = get_logger(__name__)


# ============================================================================
# 聚合结果数据类
# ============================================================================


@dataclass
class DirectionMetrics:
    """方向评估指标"""

    actual_label: DirectionLabel
    predicted_direction: PredictionDirection
    is_correct: bool
    return_pct: Decimal


@dataclass
class BrierMetrics:
    """Brier Score 指标"""

    score: Decimal | None = None
    is_valid: bool = False
    sample_count: int = 1


@dataclass
class IntervalMetrics:
    """区间覆盖率指标"""

    is_hit: bool | None = None
    is_valid: bool = False
    interval_width_pct: Decimal | None = None


@dataclass
class PathMetrics:
    """路径指标（MFE/MAE）"""

    mfe_pct: Decimal | None = None
    mae_pct: Decimal | None = None
    is_valid: bool = False


@dataclass
class PriceErrorMetrics:
    """价格误差指标"""

    mae: Decimal | None = None
    rmse: Decimal | None = None
    mape: Decimal | None = None
    is_valid: bool = False


@dataclass
class PredictionEvaluation:
    """
    单条预测的完整评估结果

    PRD 33.5–33.9：所有指标的聚合
    """

    prediction_id: str
    """ 预测ID """

    evaluated_at: dt
    """ 评估时刻 """

    # 方向评估
    direction: DirectionMetrics = field(
        default_factory=lambda: DirectionMetrics(
            actual_label=DirectionLabel.FLAT,
            predicted_direction=PredictionDirection.NEUTRAL,
            is_correct=False,
            return_pct=Decimal("0"),
        )
    )

    # Brier Score
    brier: BrierMetrics = field(default_factory=BrierMetrics)

    # 区间覆盖率
    interval: IntervalMetrics = field(default_factory=IntervalMetrics)

    # MFE/MAE
    path: PathMetrics = field(default_factory=PathMetrics)

    # 价格误差
    price_error: PriceErrorMetrics = field(default_factory=PriceErrorMetrics)

    # 失效判定
    skip_reason: str | None = None
    """ 若评估被跳过，记录原因（如 SKIPPED_NO_BASE） """

    is_valid: bool = True
    """ 是否有效（若为 false，其他指标应忽略） """

    def __post_init__(self) -> None:
        """自动判定总体有效性"""
        if self.skip_reason:
            self.is_valid = False


# ============================================================================
# 评估聚合器
# ============================================================================


_DB_TO_PREDICTION_DIRECTION: dict[str, PredictionDirection] = {
    "UP": PredictionDirection.LONG,
    "DOWN": PredictionDirection.SHORT,
    "NEUTRAL": PredictionDirection.NEUTRAL,
}


def _to_predicted_direction(direction: str) -> PredictionDirection:
    """将数据库存储的方向（UP/DOWN/NEUTRAL）映射为评估域的 PredictionDirection。

    数据库 CHECK 约束只允许 UP/DOWN/NEUTRAL，而评估规格使用 LONG/SHORT/NEUTRAL。
    """
    try:
        return _DB_TO_PREDICTION_DIRECTION[direction]
    except KeyError as exc:
        raise ValueError(f"unknown prediction direction: {direction!r}") from exc


class EvaluationAggregator:
    """预测评估聚合器"""

    @staticmethod
    def evaluate_prediction(
        db: Session,
        prediction: Prediction,
        as_of: dt | None = None,
    ) -> PredictionEvaluation:
        """
        评估单条预测

        完整流程：
        1. 验证预测状态（已到期）
        2. 获取基准价 P0（冻结时已存）
        3. 获取终点行情（OHLC）
        4. 调用 5 个评估函数
        5. 聚合结果

        Args:
            db: 数据库会话
            prediction: 预测对象
            as_of: 评估时刻（默认 UTC now）

        Returns:
            PredictionEvaluation 对象
        """
        if as_of is None:
            as_of = clock_now()

        # 创建基础评估对象
        eval_result = PredictionEvaluation(
            prediction_id=prediction.prediction_id,
            evaluated_at=as_of,
        )

        # 第 1 步：验证预测到期
        if not prediction.is_expired:
            logger.warning(
                f"Prediction {prediction.prediction_id} not expired yet",
                extra={"expiry_at": prediction.expiry_at},
            )
            eval_result.skip_reason = EvaluationSkipReason.INSUFFICIENT_DATA
            eval_result.is_valid = False
            return eval_result

        # 第 2 步：获取基准价（从 prediction.reference_price，已在发布时冻结）
        if not prediction.reference_price:
            # 如果没有基准价，无法评估
            logger.warning(
                f"No reference price for {prediction.prediction_id}",
                extra={"prediction_id": prediction.prediction_id},
            )
            eval_result.skip_reason = EvaluationSkipReason.NO_REFERENCE_PRICE
            eval_result.is_valid = False
            return eval_result

        reference_price = prediction.reference_price

        # 第 3 步：获取终点行情（预测窗口结束的收盘价）
        candle = EvaluationAggregator._get_endpoint_candle(
            db,
            prediction.symbol,
            prediction.market_type,
            prediction.prediction_window_end,
        )

        if not candle:
            logger.warning(
                f"No endpoint price for {prediction.symbol}",
                extra={
                    "symbol": prediction.symbol,
                    "window_end": prediction.prediction_window_end,
                },
            )
            eval_result.skip_reason = EvaluationSkipReason.NO_ACTUAL_PRICE
            eval_result.is_valid = False
            return eval_result

        # 第 4 步：调用 5 个评估函数
        try:
            # 4a. 方向评估
            direction_assessment = assess_direction(
                reference_price=reference_price,
                endpoint_price=candle.close,
                predicted_direction=_to_predicted_direction(prediction.direction),
            )
            eval_result.direction = DirectionMetrics(
                actual_label=direction_assessment.actual_label,
                predicted_direction=direction_assessment.predicted_direction,
                is_correct=direction_assessment.is_correct,
                return_pct=direction_assessment.return_pct,
            )

            # 4b. Brier Score（若有概率）
            if (
                prediction.probability_up
                and prediction.probability_down
                and prediction.probability_flat
            ):
                brier_result = calculate_brier_score(
                    predicted_probabilities={
                        "UP": prediction.probability_up,
                        "DOWN": prediction.probability_down,
                        "FLAT": prediction.probability_flat,
                    },
                    actual_label=direction_assessment.actual_label,
                )
                eval_result.brier = BrierMetrics(
                    score=brier_result.score,
                    is_valid=brier_result.is_valid,
                    sample_count=brier_result.sample_count,
                )
            else:
                eval_result.brier.is_valid = False

            # 4c. 区间覆盖率（若有区间）
            if prediction.price_interval_lower and prediction.price_interval_upper:
                interval_result = assess_interval_coverage(
                    endpoint_price=candle.close,
                    reference_price=reference_price,
                    predicted_lower=prediction.price_interval_lower,
                    predicted_upper=prediction.price_interval_upper,
                )
                eval_result.interval = IntervalMetrics(
                    is_hit=interval_result.is_hit,
                    is_valid=True,
                    interval_width_pct=interval_result.interval_width_pct,
                )

            # 4d. MFE/MAE（若有 high/low）
            is_long = prediction.direction == "UP"
            mfe_mae_result = calculate_mfe_mae(
                reference_price=reference_price,
                high_price=candle.high,
                low_price=candle.low,
                endpoint_price=candle.close,
                is_long=is_long,
            )
            eval_result.path = PathMetrics(
                mfe_pct=mfe_mae_result.mfe_pct,
                mae_pct=mfe_mae_result.mae_pct,
                is_valid=True,
            )

            # 4e. 价格误差（若有点价预测）
            if prediction.price_target:
                price_error_result = calculate_price_errors(
                    reference_price=reference_price,
                    predicted_price=prediction.price_target,
                    endpoint_price=candle.close,
                )
                eval_result.price_error = PriceErrorMetrics(
                    mae=price_error_result.mae,
                    rmse=price_error_result.rmse,
                    mape=price_error_result.mape,
                    is_valid=True,
                )

            eval_result.is_valid = True

        except Exception as e:
            logger.error(
                f"Evaluation failed for {prediction.prediction_id}: {e!s}",
                exc_info=True,
                extra={"prediction_id": prediction.prediction_id},
            )
            eval_result.skip_reason = "EVALUATION_ERROR"
            eval_result.is_valid = False

        return eval_result

    @staticmethod
    def _get_endpoint_candle(
        db: Session,
        symbol: str,
        market_type: str,
        window_end: dt,
    ) -> MarketCandle | None:
        """
        获取预测窗口结束时刻的收盘价

        搜索策略：取 close_time 最接近且 <= window_end 的已收盘 K 线

        Returns:
            MarketCandle 或 None
        """
        # 获取 1m K 线（最高频率，确保能捕捉到准确的终点价）
        stmt = (
            select(MarketCandle)
            .where(
                and_(
                    MarketCandle.symbol == symbol,
                    MarketCandle.market_type == market_type,
                    MarketCandle.timeframe == "1m",
                    MarketCandle.close_time <= window_end,
                    MarketCandle.is_closed == True,
                )
            )
            .order_by(MarketCandle.close_time.desc())
            .limit(1)
        )

        result = db.execute(stmt)
        candle = result.scalar_one_or_none()

        return candle
