"""
评估结果的聚合与排行计算

职责：
1. 按 Agent × 模型 × 资产 × 时间窗口分组
2. 计算每个分组的关键指标
3. 实施样本量门槛判定
4. 生成排行数据（用于前端）
"""

from dataclasses import dataclass
from datetime import datetime as dt, timedelta
from decimal import Decimal
from typing import Optional

from aicrypto.domain.evaluation.evaluation_spec import (
    SampleSizeStatus,
    assess_sample_size,
    MIN_SAMPLES,
)
from aicrypto.infrastructure.logging import get_logger

logger = get_logger(__name__)


# ============================================================================
# 聚合结果数据类
# ============================================================================


@dataclass
class MetricsGroup:
    """按维度聚合的指标组"""

    # 分组维度
    agent_id: Optional[str] = None
    model_name: Optional[str] = None
    symbol: Optional[str] = None
    window_start: Optional[dt] = None
    window_end: Optional[dt] = None

    # 样本统计
    total_predictions: int = 0
    evaluated_predictions: int = 0
    skipped_predictions: int = 0
    failed_predictions: int = 0

    # 方向指标
    direction_accuracy: Optional[Decimal] = None
    direction_coverage: Optional[Decimal] = None
    direction_sample_size: int = 0

    # Brier 指标
    brier_score: Optional[Decimal] = None
    brier_coverage: Optional[Decimal] = None
    brier_sample_size: int = 0

    # 区间覆盖率
    interval_hit_rate: Optional[Decimal] = None
    interval_avg_width_pct: Optional[Decimal] = None
    interval_sample_size: int = 0

    # MFE/MAE
    avg_mfe_pct: Optional[Decimal] = None
    avg_mae_pct: Optional[Decimal] = None
    path_sample_size: int = 0

    # 总体评价
    evaluator_version: str = "v1.0.0"
    """ 口径版本 """

    @property
    def direction_status(self) -> SampleSizeStatus:
        """方向指标的样本量状态"""
        return assess_sample_size(self.direction_sample_size, "direction_accuracy")

    @property
    def brier_status(self) -> SampleSizeStatus:
        """Brier 指标的样本量状态"""
        return assess_sample_size(self.brier_sample_size, "brier_ece")

    @property
    def interval_status(self) -> SampleSizeStatus:
        """区间指标的样本量状态"""
        return assess_sample_size(self.interval_sample_size, "ratio")

    @property
    def path_status(self) -> SampleSizeStatus:
        """路径指标的样本量状态"""
        return assess_sample_size(self.path_sample_size, "max_drawdown")

    def should_rank(self, metric: str) -> bool:
        """
        判定指标是否足以参与排名

        PRD 33.6.2：
        - N < N_min：不参与排名
        - N_min ≤ N < 2×N_min：标 LOW_CONFIDENCE，不参与排名
        - N ≥ 2×N_min：正常排名
        """
        if metric == "direction":
            status = self.direction_status
        elif metric == "brier":
            status = self.brier_status
        elif metric == "interval":
            status = self.interval_status
        elif metric == "path":
            status = self.path_status
        else:
            return False

        return status == SampleSizeStatus.SUFFICIENT


# ============================================================================
# 聚合计算器
# ============================================================================


class MetricsAggregator:
    """评估指标聚合计算"""

    @staticmethod
    def aggregate_direction_metrics(
        total: int,
        correct: int,
    ) -> tuple[Optional[Decimal], Optional[Decimal]]:
        """
        计算方向准确率与覆盖率

        PRD 33.3.2：
        - Accuracy = #(correct) / #(total)
        - Coverage = 参与评估的样本数 / 全部样本数

        Args:
            total: 参与评估的样本总数（≥ N_min 才计算）
            correct: 预测正确的样本数

        Returns:
            (accuracy, coverage)
        """
        if total == 0:
            return None, None

        accuracy = Decimal(correct) / Decimal(total) * 100
        return accuracy, Decimal("100.00")  # 覆盖率 = 100%（全参与）

    @staticmethod
    def aggregate_brier_score(
        brier_values: list[Decimal],
    ) -> Optional[Decimal]:
        """
        计算平均 Brier Score

        PRD 33.4.2：mean(BS_i)

        Args:
            brier_values: 单条预测的 Brier Score 列表

        Returns:
            平均值或 None
        """
        if not brier_values:
            return None

        total = sum(brier_values)
        avg = total / Decimal(len(brier_values))
        return avg

    @staticmethod
    def aggregate_interval_metrics(
        hit_count: int,
        total_count: int,
        width_pct_values: list[Decimal],
    ) -> tuple[Optional[Decimal], Optional[Decimal]]:
        """
        计算区间覆盖率与平均宽度

        PRD 33.5.2：
        - Hit Rate = #(hit) / #(total)
        - Avg Width = mean(width_pct_i)

        Args:
            hit_count: 终点落入区间的样本数
            total_count: 总样本数
            width_pct_values: 各样本的区间宽度（%）

        Returns:
            (hit_rate, avg_width)
        """
        if total_count == 0:
            return None, None

        hit_rate = Decimal(hit_count) / Decimal(total_count) * 100

        if width_pct_values:
            avg_width = sum(width_pct_values) / Decimal(len(width_pct_values))
        else:
            avg_width = None

        return hit_rate, avg_width

    @staticmethod
    def aggregate_path_metrics(
        mfe_values: list[Decimal],
        mae_values: list[Decimal],
    ) -> tuple[Optional[Decimal], Optional[Decimal]]:
        """
        计算平均 MFE/MAE

        PRD 33.5.3：mean(MFE_i), mean(MAE_i)

        Args:
            mfe_values: 各样本的 MFE（%）
            mae_values: 各样本的 MAE（%）

        Returns:
            (avg_mfe, avg_mae)
        """
        avg_mfe = None
        avg_mae = None

        if mfe_values:
            avg_mfe = sum(mfe_values) / Decimal(len(mfe_values))

        if mae_values:
            avg_mae = sum(mae_values) / Decimal(len(mae_values))

        return avg_mfe, avg_mae

    @staticmethod
    def create_summary_dict(group: MetricsGroup) -> dict:
        """
        将 MetricsGroup 转换为可序列化的字典（用于前端展示）

        包含：
        - 分组信息
        - 所有指标值
        - 样本量与状态标记
        - 排名资格判定
        """
        summary = {
            # 分组维度
            "agent_id": group.agent_id,
            "model_name": group.model_name,
            "symbol": group.symbol,
            "window": {
                "start": group.window_start.isoformat() if group.window_start else None,
                "end": group.window_end.isoformat() if group.window_end else None,
            },
            # 样本统计
            "sample_stats": {
                "total": group.total_predictions,
                "evaluated": group.evaluated_predictions,
                "skipped": group.skipped_predictions,
                "failed": group.failed_predictions,
            },
            # 方向指标
            "direction": {
                "accuracy_pct": float(group.direction_accuracy) if group.direction_accuracy else None,
                "coverage_pct": float(group.direction_coverage) if group.direction_coverage else None,
                "sample_size": group.direction_sample_size,
                "status": group.direction_status.value,
                "can_rank": group.should_rank("direction"),
            },
            # Brier 指标
            "brier": {
                "score": float(group.brier_score) if group.brier_score else None,
                "coverage_pct": float(group.brier_coverage) if group.brier_coverage else None,
                "sample_size": group.brier_sample_size,
                "status": group.brier_status.value,
                "can_rank": group.should_rank("brier"),
            },
            # 区间覆盖率
            "interval": {
                "hit_rate_pct": float(group.interval_hit_rate) if group.interval_hit_rate else None,
                "avg_width_pct": float(group.interval_avg_width_pct) if group.interval_avg_width_pct else None,
                "sample_size": group.interval_sample_size,
                "status": group.interval_status.value,
                "can_rank": group.should_rank("interval"),
            },
            # 路径指标
            "path": {
                "avg_mfe_pct": float(group.avg_mfe_pct) if group.avg_mfe_pct else None,
                "avg_mae_pct": float(group.avg_mae_pct) if group.avg_mae_pct else None,
                "sample_size": group.path_sample_size,
                "status": group.path_status.value,
                "can_rank": group.should_rank("path"),
            },
            # 元数据
            "evaluator_version": group.evaluator_version,
        }
        return summary
