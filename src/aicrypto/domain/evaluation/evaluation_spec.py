"""
Evaluation口径定义（PRD 第 33 章）

本模块定义所有评估相关的常数与类型约定：
- 基准价 P0 的定义与数据新鲜度约束
- 方向标签阈值与二分类判定规则
- 最小样本量门槛（`N_min`）与 `INSUFFICIENT_SAMPLE` 行为
- 指标版本化机制
"""

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import NamedTuple

# ============================================================================
# 33.2 基准价 P0 定义
# ============================================================================

# 基准价的最大新鲜度要求：成交距发布时间不得超过 5 秒（PRD 33.2）
REFERENCE_PRICE_MAX_STALENESS_SECONDS = 5

# ============================================================================
# 33.3 方向评估与标签定义
# ============================================================================


class DirectionLabel(str, Enum):
    """窗口终点的方向标签（PRD 33.3.1）"""

    UP = "UP"  # r(t1) > θ
    DOWN = "DOWN"  # r(t1) < -θ
    FLAT = "FLAT"  # |r(t1)| ≤ θ


class PredictionDirection(str, Enum):
    """预测方向（LONG/SHORT/NEUTRAL，不同于实际标签）"""

    LONG = "LONG"
    SHORT = "SHORT"
    NEUTRAL = "NEUTRAL"


# 方向阈值 θ（初始 0.30%，待 N≥200 后按资产校准，PRD 33.3.1）
DIRECTION_THRESHOLD_PCT = Decimal("0.30")  # 百分比单位


# ============================================================================
# 33.4 概率与 Brier Score
# ============================================================================

# Brier Score 仅对这两个场景有效
BRIER_SCORE_BRIER_THRESHOLD = Decimal("0.25")  # 恒定预测 0.5 时的 Brier 值


# ============================================================================
# 33.6 最小样本量门槛
# ============================================================================


class SampleSizeThreshold(NamedTuple):
    """最小样本量定义（PRD 33.6.1）"""

    insufficient: int  # N_min：样本不足的下界
    low_confidence: int  # 2×N_min：低置信度的上界


# 各类指标的样本量门槛
MIN_SAMPLES = {
    "ratio": SampleSizeThreshold(
        insufficient=30, low_confidence=60
    ),  # 比率类（Accuracy、Coverage）
    "direction_accuracy": SampleSizeThreshold(insufficient=50, low_confidence=100),  # 单组方向精度
    "brier_ece": SampleSizeThreshold(insufficient=100, low_confidence=200),  # Brier / ECE
    "economic": SampleSizeThreshold(insufficient=100, low_confidence=200),  # 经济性指标
    "max_drawdown": SampleSizeThreshold(insufficient=50, low_confidence=100),  # MDD
    "cost_ratio": SampleSizeThreshold(insufficient=50, low_confidence=100),  # 成本占比
}


def get_min_sample_threshold(metric_type: str) -> SampleSizeThreshold:
    """获取指定指标类型的最小样本量阈值"""
    if metric_type not in MIN_SAMPLES:
        raise ValueError(f"Unknown metric type: {metric_type}")
    return MIN_SAMPLES[metric_type]


class SampleSizeStatus(str, Enum):
    """样本量状态标记（PRD 33.6.2）"""

    INSUFFICIENT = "INSUFFICIENT"  # N < N_min：无法计算
    LOW_CONFIDENCE = "LOW_CONFIDENCE"  # N_min ≤ N < 2×N_min：有值但低置信度
    SUFFICIENT = "SUFFICIENT"  # N ≥ 2×N_min：正常状态


def assess_sample_size(n: int, metric_type: str) -> SampleSizeStatus:
    """评估样本数是否满足指标要求（PRD 33.6.2）"""
    threshold = get_min_sample_threshold(metric_type)
    if n < threshold.insufficient:
        return SampleSizeStatus.INSUFFICIENT
    if n < threshold.low_confidence:
        return SampleSizeStatus.LOW_CONFIDENCE
    return SampleSizeStatus.SUFFICIENT


# ============================================================================
# 33.8 口径版本化
# ============================================================================

# 当前口径版本（遵循语义化版本号，PRD 33.8）
# - 破坏性变更（改公式、改标签定义、改阈值）→ 升主版本
# - 非破坏性变更（新增指标、扩展字段）→ 升次版本
EVALUATOR_VERSION = "v1.0.0"

# 口径说明（以备破坏性变更时追踪原因）
EVALUATOR_VERSION_NOTES = {
    "v1.0.0": (
        "初始口径：\n"
        "- 基准价 P0：已接收最新成交价，新鲜度 ≤5s（PRD 33.2）\n"
        "- 方向阈值 θ=0.30%（初值，待 N≥200 后按资产校准）\n"
        "- 二分类 Accuracy：排除 FLAT 与 NEUTRAL（PRD 33.3.2）\n"
        "- Brier：三分类（UP/DOWN/FLAT），样本量门槛 N≥100\n"
        "- MFE/MAE：基于 K 线 high/low，窗口内极值\n"
        "- 重叠去重：50% 交集作为重叠判定（PRD 33.7）"
    )
}

# ============================================================================
# 33.9 双轨经济性指标口径
# ============================================================================


@dataclass
class EconomicIndicatorSpec:
    """轨道 B（经济性）指标定义（PRD 33.9）"""

    # 收益相关
    net_return: str = "Σ(净盈亏) / 初始权益"
    pnl_ratio: str = "mean(盈利净盈亏) / |mean(亏损净盈亏)|"
    expected_value: str = "胜率 × 平均盈利 − 败率 × 平均亏损"

    # 成本与风险
    cost_ratio: str = "Σ成本 / Σ毛利"
    max_drawdown: str = "权益曲线 max(peak - trough)/peak"

    # 风险调整
    sharpe_ratio: str = "mean(r) / std(r)，按交易收益计算，不年化"
    sortino_ratio: str = "mean(r) / downside_deviation"

    # 资金效率
    capital_utilization: str = "Σ(持仓保证金 × 时长) / (权益 × 总时长)"


# 不年化（PRD 33.9「口径要点」第 1 条）
ECONOMIC_INDICATORS_NO_ANNUALIZATION = True

# ============================================================================
# 评估跳过条件
# ============================================================================


class EvaluationSkipReason(str, Enum):
    """预测评估被跳过的原因"""

    NO_REFERENCE_PRICE = "SKIPPED_NO_BASE"  # 评估时刻无有效基准价（PRD 33.2）
    NO_ACTUAL_PRICE = "SKIPPED_NO_OUTCOME"  # 窗口结束时无有效行情
    INSUFFICIENT_DATA = "SKIPPED_INSUFFICIENT_DATA"  # 数据质量不足


# ============================================================================
# 重叠窗口去重规则（PRD 33.7）
# ============================================================================

OVERLAP_RATIO_THRESHOLD = Decimal("0.50")  # 50% 交集判定为重叠（PRD 33.7.1）


# ============================================================================
# 评估计算的隔离原则（PRD 33.10）
# ============================================================================

# 评估必须只使用冻结的基准价和已截止的快照数据
# 评估运行时刻必须在窗口结束后（`t1` 后），禁止未来数据泄漏
EVALUATION_REQUIRES_WINDOW_CLOSURE = True  # 强制执行
EVALUATION_REQUIRES_FROZEN_REFERENCE = True  # 基准价一旦落库不可变
