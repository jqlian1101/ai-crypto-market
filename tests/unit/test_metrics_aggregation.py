"""
聚合指标计算的单元测试
"""

from decimal import Decimal

import pytest

from aicrypto.domain.evaluation.evaluation_spec import SampleSizeStatus
from aicrypto.services.metrics_aggregation import MetricsAggregator, MetricsGroup


class TestMetricsGroup:
    """MetricsGroup 数据类测试"""

    def test_creation(self):
        """应能创建指标组"""
        group = MetricsGroup(
            agent_id="agent_001",
            symbol="BTCUSDT",
            total_predictions=100,
            evaluated_predictions=95,
            direction_sample_size=95,
            direction_accuracy=Decimal("65.00"),
        )
        assert group.agent_id == "agent_001"
        assert group.total_predictions == 100

    def test_direction_status_insufficient(self):
        """样本数 < 50 时应返回 INSUFFICIENT"""
        group = MetricsGroup(direction_sample_size=30)
        assert group.direction_status == SampleSizeStatus.INSUFFICIENT

    def test_direction_status_low_confidence(self):
        """50 ≤ 样本 < 100 时应返回 LOW_CONFIDENCE"""
        group = MetricsGroup(direction_sample_size=75)
        assert group.direction_status == SampleSizeStatus.LOW_CONFIDENCE

    def test_direction_status_sufficient(self):
        """样本 ≥ 100 时应返回 SUFFICIENT"""
        group = MetricsGroup(direction_sample_size=100)
        assert group.direction_status == SampleSizeStatus.SUFFICIENT

    def test_brier_status(self):
        """Brier 的 N_min 为 100；PRD 33.6.2 三级：<100 INSUFFICIENT，[100,200) LOW_CONFIDENCE，≥200 SUFFICIENT"""
        group_low = MetricsGroup(brier_sample_size=50)
        assert group_low.brier_status == SampleSizeStatus.INSUFFICIENT

        # 100 恰为 N_min：有值但低置信度，不是「充足」
        group_min = MetricsGroup(brier_sample_size=100)
        assert group_min.brier_status == SampleSizeStatus.LOW_CONFIDENCE

        group_sufficient = MetricsGroup(brier_sample_size=200)
        assert group_sufficient.brier_status == SampleSizeStatus.SUFFICIENT

    def test_should_rank_sufficient(self):
        """样本 ≥ 2×N_min 时应允许排名"""
        group = MetricsGroup(direction_sample_size=100)
        assert group.should_rank("direction") is True

    def test_should_rank_insufficient(self):
        """样本 < 2×N_min 时不允许排名"""
        group = MetricsGroup(direction_sample_size=30)
        assert group.should_rank("direction") is False


class TestMetricsAggregator:
    """聚合计算器测试"""

    def test_aggregate_direction_metrics(self):
        """应计算方向准确率"""
        accuracy, coverage = MetricsAggregator.aggregate_direction_metrics(
            total=100,
            correct=65,
        )
        assert accuracy == Decimal("65.00")
        assert coverage == Decimal("100.00")

    def test_aggregate_direction_zero_sample(self):
        """零样本应返回 None"""
        accuracy, coverage = MetricsAggregator.aggregate_direction_metrics(
            total=0,
            correct=0,
        )
        assert accuracy is None
        assert coverage is None

    def test_aggregate_brier_score(self):
        """应计算平均 Brier Score"""
        brier_values = [
            Decimal("0.10"),
            Decimal("0.20"),
            Decimal("0.30"),
        ]
        avg = MetricsAggregator.aggregate_brier_score(brier_values)
        assert float(avg) == pytest.approx(0.2, rel=0.01)

    def test_aggregate_brier_empty(self):
        """空列表应返回 None"""
        avg = MetricsAggregator.aggregate_brier_score([])
        assert avg is None

    def test_aggregate_interval_metrics(self):
        """应计算区间覆盖率与宽度"""
        hit_rate, avg_width = MetricsAggregator.aggregate_interval_metrics(
            hit_count=80,
            total_count=100,
            width_pct_values=[Decimal("5.00"), Decimal("6.00"), Decimal("7.00")],
        )
        assert hit_rate == Decimal("80.00")
        assert float(avg_width) == pytest.approx(6.0, rel=0.01)

    def test_aggregate_path_metrics(self):
        """应计算平均 MFE/MAE"""
        avg_mfe, avg_mae = MetricsAggregator.aggregate_path_metrics(
            mfe_values=[Decimal("2.00"), Decimal("3.00")],
            mae_values=[Decimal("1.00"), Decimal("0.50")],
        )
        assert float(avg_mfe) == pytest.approx(2.5, rel=0.01)
        assert float(avg_mae) == pytest.approx(0.75, rel=0.01)

    def test_create_summary_dict(self):
        """应生成可序列化的摘要"""
        from datetime import datetime as dt

        group = MetricsGroup(
            agent_id="agent_001",
            symbol="BTCUSDT",
            window_start=dt(2026, 11, 29),
            window_end=dt(2026, 11, 30),
            total_predictions=100,
            evaluated_predictions=95,
            direction_accuracy=Decimal("65.00"),
            direction_sample_size=95,
        )
        summary = MetricsAggregator.create_summary_dict(group)

        assert summary["agent_id"] == "agent_001"
        assert summary["symbol"] == "BTCUSDT"
        assert summary["sample_stats"]["total"] == 100
        assert summary["direction"]["accuracy_pct"] == 65.0
        assert summary["direction"]["can_rank"] is False  # 95 < 100
