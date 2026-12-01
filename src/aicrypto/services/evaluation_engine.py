"""
预测评估引擎

职责：
1. 方向标签判定（PRD 33.3）
2. 方向准确率计算（二分类与三分类）
3. Brier Score 计算（PRD 33.4.2）
4. 区间覆盖率（PRD 33.5.2）
5. MFE/MAE 计算（PRD 33.5.3）
6. 价格误差指标（PRD 33.5.1）
"""

from dataclasses import dataclass
from decimal import Decimal

from aicrypto.domain.evaluation.evaluation_spec import (
    DIRECTION_THRESHOLD_PCT,
    DirectionLabel,
    PredictionDirection,
)

# ============================================================================
# 方向评估（PRD 33.3）
# ============================================================================


@dataclass
class DirectionAssessment:
    """方向评估结果"""

    actual_label: DirectionLabel  # 实际标签（UP/DOWN/FLAT）
    predicted_direction: PredictionDirection  # 预测方向（LONG/SHORT/NEUTRAL）
    is_correct: bool  # 预测是否正确
    return_pct: Decimal  # 实际收益率 r(t1)（百分比）


def assess_direction(
    reference_price: Decimal,
    endpoint_price: Decimal,
    predicted_direction: PredictionDirection,
    threshold_pct: Decimal = DIRECTION_THRESHOLD_PCT,
) -> DirectionAssessment:
    """
    评估预测方向是否正确

    PRD 33.3 标签定义：
    - θ = threshold_pct (初值 0.30%)
    - r(t1) = (endpoint_price - reference_price) / reference_price * 100
    - r(t1) > θ → UP
    - r(t1) < -θ → DOWN
    - 否则 → FLAT

    Args:
        reference_price: 基准价 P0
        endpoint_price: 窗口终点收盘价
        predicted_direction: 预测方向（LONG/SHORT/NEUTRAL）
        threshold_pct: 方向阈值（百分比，默认 0.30%）

    Returns:
        DirectionAssessment 对象
    """
    # 计算实际收益率
    if reference_price <= 0:
        raise ValueError(f"Invalid reference_price: {reference_price}")

    return_pct = (endpoint_price - reference_price) / reference_price * 100

    # 判定实际标签
    if return_pct > threshold_pct:
        actual_label = DirectionLabel.UP
    elif return_pct < -threshold_pct:
        actual_label = DirectionLabel.DOWN
    else:
        actual_label = DirectionLabel.FLAT

    # 判定是否正确
    is_correct = False
    if (
        (predicted_direction == PredictionDirection.LONG and actual_label == DirectionLabel.UP)
        or (
            predicted_direction == PredictionDirection.SHORT and actual_label == DirectionLabel.DOWN
        )
        or (
            predicted_direction == PredictionDirection.NEUTRAL
            and actual_label == DirectionLabel.FLAT
        )
    ):
        is_correct = True

    return DirectionAssessment(
        actual_label=actual_label,
        predicted_direction=predicted_direction,
        is_correct=is_correct,
        return_pct=return_pct,
    )


# ============================================================================
# Brier Score 计算（PRD 33.4.2）
# ============================================================================


@dataclass
class BrierScoreResult:
    """Brier Score 计算结果"""

    score: Decimal  # Brier Score (0-2 范围)
    is_valid: bool  # 是否有效（概率非空且到期标签已确定）
    sample_count: int  # 参与计算的样本数


def calculate_brier_score(
    predicted_probabilities: dict[str, Decimal],
    actual_label: DirectionLabel,
) -> BrierScoreResult:
    """
    计算单样本 Brier Score

    PRD 33.4.2：
    - 使用三分类 (UP/DOWN/FLAT) 概率
    - Brier = mean(Σ_k (p_k - y_k)²) 其中 y_k ∈ {0, 1}
    - 对于二分类简化：Brier = (p - y)²（其中 p 为目标类概率，y 为 0/1）

    三分类公式：
    BS = (p_UP - y_UP)² + (p_DOWN - y_DOWN)² + (p_FLAT - y_FLAT)²

    Args:
        predicted_probabilities: {"UP": prob, "DOWN": prob, "FLAT": prob}
        actual_label: 实际标签

    Returns:
        BrierScoreResult
    """
    # 验证概率
    if not predicted_probabilities:
        return BrierScoreResult(score=Decimal(0), is_valid=False, sample_count=0)

    # 检查必要的概率
    required_keys = {"UP", "DOWN", "FLAT"}
    if not all(k in predicted_probabilities for k in required_keys):
        return BrierScoreResult(score=Decimal(0), is_valid=False, sample_count=0)

    # 验证概率总和为 1
    prob_sum: Decimal = sum(predicted_probabilities.values(), Decimal(0))
    if abs(prob_sum - 1) > Decimal("0.01"):  # 允许 1% 误差
        return BrierScoreResult(score=Decimal(0), is_valid=False, sample_count=0)

    # 创建真值向量
    actual_vector = {
        "UP": Decimal(1) if actual_label == DirectionLabel.UP else Decimal(0),
        "DOWN": Decimal(1) if actual_label == DirectionLabel.DOWN else Decimal(0),
        "FLAT": Decimal(1) if actual_label == DirectionLabel.FLAT else Decimal(0),
    }

    # 计算 Brier Score：Σ_k (p_k - y_k)²
    brier: Decimal = sum(
        ((predicted_probabilities[k] - actual_vector[k]) ** 2 for k in required_keys),
        Decimal(0),
    )

    return BrierScoreResult(score=brier, is_valid=True, sample_count=1)


# ============================================================================
# 区间覆盖率计算（PRD 33.5.2）
# ============================================================================


@dataclass
class IntervalCoverageResult:
    """区间覆盖率结果"""

    is_hit: bool  # 终点是否落入区间
    interval_width_pct: Decimal  # 区间宽度占基准价的比例
    actual_price: Decimal  # 实际终点价
    lower_bound: Decimal  # 预测下界
    upper_bound: Decimal  # 预测上界


def assess_interval_coverage(
    endpoint_price: Decimal,
    reference_price: Decimal,
    predicted_lower: Decimal,
    predicted_upper: Decimal,
) -> IntervalCoverageResult:
    """
    评估实际价格是否落入预测区间

    PRD 33.5.2：
    - 区间为预测时创建的 [lower, upper]，不得事后修改
    - 覆盖率必须与区间宽度并排展示

    Args:
        endpoint_price: 窗口终点收盘价
        reference_price: 基准价 P0
        predicted_lower: 预测区间下界
        predicted_upper: 预测区间上界

    Returns:
        IntervalCoverageResult
    """
    is_hit = predicted_lower <= endpoint_price <= predicted_upper
    interval_width = predicted_upper - predicted_lower
    interval_width_pct = (interval_width / reference_price) * 100

    return IntervalCoverageResult(
        is_hit=is_hit,
        interval_width_pct=interval_width_pct,
        actual_price=endpoint_price,
        lower_bound=predicted_lower,
        upper_bound=predicted_upper,
    )


# ============================================================================
# MFE/MAE 计算（PRD 33.5.3）
# ============================================================================


@dataclass
class MFEMAEResult:
    """MFE/MAE 计算结果"""

    mfe_pct: Decimal  # 最大有利变动（百分比）
    mae_pct: Decimal  # 最大不利变动（百分比）
    is_long: bool  # 是否 LONG 预测


def calculate_mfe_mae(
    reference_price: Decimal,
    high_price: Decimal,
    low_price: Decimal,
    endpoint_price: Decimal,
    is_long: bool,
) -> MFEMAEResult:
    """
    计算最大有利/不利变动（路径指标）

    PRD 33.5.3：
    对 LONG：
    - MFE = (max(high, endpoint) - reference) / reference * 100
    - MAE = (reference - min(low, endpoint)) / reference * 100

    对 SHORT：
    - MFE = (reference - min(low, endpoint)) / reference * 100
    - MAE = (max(high, endpoint) - reference) / reference * 100

    Args:
        reference_price: 基准价 P0
        high_price: 窗口内最高价
        low_price: 窗口内最低价
        endpoint_price: 终点收盘价
        is_long: 是否 LONG（否则 SHORT）

    Returns:
        MFEMAEResult
    """
    if reference_price <= 0:
        raise ValueError(f"Invalid reference_price: {reference_price}")

    if is_long:
        # LONG：有利=向上，不利=向下
        max_price = max(high_price, endpoint_price)
        min_price = min(low_price, endpoint_price)
        mfe_pct = (max_price - reference_price) / reference_price * 100
        mae_pct = (reference_price - min_price) / reference_price * 100
    else:
        # SHORT：有利=向下，不利=向上
        max_price = max(high_price, endpoint_price)
        min_price = min(low_price, endpoint_price)
        mfe_pct = (reference_price - min_price) / reference_price * 100
        mae_pct = (max_price - reference_price) / reference_price * 100

    return MFEMAEResult(
        mfe_pct=mfe_pct,
        mae_pct=mae_pct,
        is_long=is_long,
    )


# ============================================================================
# 价格误差指标（PRD 33.5.1）
# ============================================================================


@dataclass
class PriceErrorMetrics:
    """价格误差指标"""

    mae: Decimal | None = None  # 平均绝对误差
    rmse: Decimal | None = None  # 均方根误差
    mape: Decimal | None = None  # 平均绝对百分比误差


def calculate_price_errors(
    reference_price: Decimal,
    predicted_price: Decimal,
    endpoint_price: Decimal,
) -> PriceErrorMetrics:
    """
    计算点价预测的误差指标

    PRD 33.5.1：
    - MAE = |endpoint - predicted| / reference * 100 (百分比)
    - 对单样本：MAE = RMSE = endpoint - predicted 的绝对值
    - MAPE = |endpoint - predicted| / reference_price

    Args:
        reference_price: 基准价
        predicted_price: 预测价格
        endpoint_price: 终点收盘价

    Returns:
        PriceErrorMetrics
    """
    if reference_price <= 0:
        raise ValueError(f"Invalid reference_price: {reference_price}")

    error = abs(endpoint_price - predicted_price)
    mae = error
    rmse = error
    mape = (error / reference_price) * 100

    return PriceErrorMetrics(mae=mae, rmse=rmse, mape=mape)
