"""
评估引擎的单元测试

验证内容：
- 方向标签判定与准确率
- Brier Score 计算
- 区间覆盖率评估
- MFE/MAE 计算
- 价格误差指标
"""

from decimal import Decimal

import pytest

from aicrypto.domain.evaluation.evaluation_spec import DirectionLabel, PredictionDirection
from aicrypto.services.evaluation_engine import (
    assess_direction,
    assess_interval_coverage,
    calculate_brier_score,
    calculate_mfe_mae,
    calculate_price_errors,
)


class TestDirectionAssessment:
    """方向评估（PRD 33.3）"""

    def test_direction_up_above_threshold(self):
        """收益率 > θ 应判为 UP"""
        result = assess_direction(
            reference_price=Decimal("100.00"),
            endpoint_price=Decimal("100.50"),  # +0.50%
            predicted_direction=PredictionDirection.LONG,
            threshold_pct=Decimal("0.30"),
        )
        assert result.actual_label == DirectionLabel.UP
        assert result.is_correct is True

    def test_direction_down_below_threshold(self):
        """收益率 < -θ 应判为 DOWN"""
        result = assess_direction(
            reference_price=Decimal("100.00"),
            endpoint_price=Decimal("99.50"),  # -0.50%
            predicted_direction=PredictionDirection.SHORT,
            threshold_pct=Decimal("0.30"),
        )
        assert result.actual_label == DirectionLabel.DOWN
        assert result.is_correct is True

    def test_direction_flat_within_threshold(self):
        """|收益率| ≤ θ 应判为 FLAT"""
        result = assess_direction(
            reference_price=Decimal("100.00"),
            endpoint_price=Decimal("100.20"),  # +0.20% < 0.30%
            predicted_direction=PredictionDirection.LONG,
            threshold_pct=Decimal("0.30"),
        )
        assert result.actual_label == DirectionLabel.FLAT
        assert result.is_correct is False  # LONG 预测但结果 FLAT

    def test_direction_mismatch_loss(self):
        """预测与实际不符应标记为错误"""
        result = assess_direction(
            reference_price=Decimal("100.00"),
            endpoint_price=Decimal("99.00"),  # -1.00%
            predicted_direction=PredictionDirection.LONG,
            threshold_pct=Decimal("0.30"),
        )
        assert result.actual_label == DirectionLabel.DOWN
        assert result.is_correct is False

    def test_neutral_matches_flat(self):
        """NEUTRAL 预测应与 FLAT 标签相配"""
        result = assess_direction(
            reference_price=Decimal("100.00"),
            endpoint_price=Decimal("100.10"),
            predicted_direction=PredictionDirection.NEUTRAL,
            threshold_pct=Decimal("0.30"),
        )
        assert result.actual_label == DirectionLabel.FLAT
        assert result.is_correct is True

    def test_return_pct_calculation(self):
        """应正确计算收益率百分比，且超过阈值判为 UP"""
        result = assess_direction(
            reference_price=Decimal("42000.00"),
            endpoint_price=Decimal("42126.00"),  # +0.30%，恰好等于阈值
            predicted_direction=PredictionDirection.LONG,
            threshold_pct=Decimal("0.30"),
        )
        # (42126 - 42000) / 42000 = 0.003 = 0.30%
        assert result.return_pct == Decimal("0.30")
        # PRD 33.3：判定为严格大于 θ（r > θ → UP），等于阈值属于 FLAT
        assert result.actual_label == DirectionLabel.FLAT

    def test_strictly_above_threshold_is_up(self):
        """严格超过阈值（+0.31%）才判为 UP。"""
        result = assess_direction(
            reference_price=Decimal("42000.00"),
            endpoint_price=Decimal("42130.20"),  # +0.31%
            predicted_direction=PredictionDirection.LONG,
            threshold_pct=Decimal("0.30"),
        )
        assert result.actual_label == DirectionLabel.UP

    def test_custom_threshold(self):
        """应支持自定义阈值"""
        result_narrow = assess_direction(
            reference_price=Decimal("100.00"),
            endpoint_price=Decimal("100.10"),
            predicted_direction=PredictionDirection.LONG,
            threshold_pct=Decimal("0.05"),  # 更严格
        )
        assert result_narrow.actual_label == DirectionLabel.UP

        result_wide = assess_direction(
            reference_price=Decimal("100.00"),
            endpoint_price=Decimal("100.10"),
            predicted_direction=PredictionDirection.LONG,
            threshold_pct=Decimal("0.20"),  # 更宽松
        )
        assert result_wide.actual_label == DirectionLabel.FLAT


class TestBrierScore:
    """Brier Score 计算（PRD 33.4.2）"""

    def test_brier_perfect_prediction(self):
        """完全正确的预测 Brier = 0"""
        result = calculate_brier_score(
            predicted_probabilities={
                "UP": Decimal("1.00"),
                "DOWN": Decimal("0.00"),
                "FLAT": Decimal("0.00"),
            },
            actual_label=DirectionLabel.UP,
        )
        assert result.is_valid is True
        assert result.score == Decimal("0.00")

    def test_brier_worst_prediction(self):
        """完全错误的预测 Brier 应很高"""
        result = calculate_brier_score(
            predicted_probabilities={
                "UP": Decimal("0.00"),
                "DOWN": Decimal("0.00"),
                "FLAT": Decimal("1.00"),
            },
            actual_label=DirectionLabel.UP,
        )
        # (0-1)^2 + (0-0)^2 + (1-0)^2 = 1 + 0 + 1 = 2.00
        assert result.is_valid is True
        assert result.score == Decimal("2.00")

    def test_brier_uncertain_prediction(self):
        """均匀概率 Brier 应为 0.667"""
        result = calculate_brier_score(
            predicted_probabilities={
                "UP": Decimal("0.3333"),
                "DOWN": Decimal("0.3333"),
                "FLAT": Decimal("0.3334"),
            },
            actual_label=DirectionLabel.UP,
        )
        # (1/3 - 1)^2 + (1/3 - 0)^2 + (1/3 - 0)^2 ≈ 0.44 + 0.11 + 0.11 = 0.67
        assert result.is_valid is True
        assert 0.6 < float(result.score) < 0.7

    def test_brier_missing_probabilities(self):
        """概率缺失应标记为无效"""
        result = calculate_brier_score(
            predicted_probabilities={"UP": Decimal("0.5"), "DOWN": Decimal("0.5")},
            actual_label=DirectionLabel.UP,
        )
        assert result.is_valid is False

    def test_brier_invalid_sum(self):
        """概率总和不为 1 应标记为无效"""
        result = calculate_brier_score(
            predicted_probabilities={
                "UP": Decimal("0.3"),
                "DOWN": Decimal("0.3"),
                "FLAT": Decimal("0.3"),
            },
            actual_label=DirectionLabel.UP,
        )
        assert result.is_valid is False


class TestIntervalCoverage:
    """区间覆盖率（PRD 33.5.2）"""

    def test_interval_hit(self):
        """终点在区间内应返回 hit=true"""
        result = assess_interval_coverage(
            endpoint_price=Decimal("42500.00"),
            reference_price=Decimal("42000.00"),
            predicted_lower=Decimal("42000.00"),
            predicted_upper=Decimal("43000.00"),
        )
        assert result.is_hit is True

    def test_interval_miss_above(self):
        """终点在区间上方应返回 hit=false"""
        result = assess_interval_coverage(
            endpoint_price=Decimal("43500.00"),
            reference_price=Decimal("42000.00"),
            predicted_lower=Decimal("42000.00"),
            predicted_upper=Decimal("43000.00"),
        )
        assert result.is_hit is False

    def test_interval_miss_below(self):
        """终点在区间下方应返回 hit=false"""
        result = assess_interval_coverage(
            endpoint_price=Decimal("41500.00"),
            reference_price=Decimal("42000.00"),
            predicted_lower=Decimal("42000.00"),
            predicted_upper=Decimal("43000.00"),
        )
        assert result.is_hit is False

    def test_interval_width_calculation(self):
        """应正确计算区间宽度百分比"""
        result = assess_interval_coverage(
            endpoint_price=Decimal("42500.00"),
            reference_price=Decimal("42000.00"),
            predicted_lower=Decimal("41000.00"),
            predicted_upper=Decimal("43000.00"),
        )
        # (43000 - 41000) / 42000 = 2000 / 42000 ≈ 4.76%
        assert float(result.interval_width_pct) == pytest.approx(4.761, rel=0.01)


class TestMFEMAE:
    """MFE/MAE 计算（PRD 33.5.3）"""

    def test_long_mfe_mae(self):
        """LONG 预测 MFE 应为向上变动，MAE 为向下变动"""
        result = calculate_mfe_mae(
            reference_price=Decimal("100.00"),
            high_price=Decimal("102.00"),
            low_price=Decimal("99.00"),
            endpoint_price=Decimal("101.00"),
            is_long=True,
        )
        # MFE = (102 - 100) / 100 = 2%
        # MAE = (100 - 99) / 100 = 1%
        assert result.mfe_pct == Decimal("2.00")
        assert result.mae_pct == Decimal("1.00")
        assert result.is_long is True

    def test_short_mfe_mae(self):
        """SHORT 预测 MFE 应为向下变动，MAE 为向上变动"""
        result = calculate_mfe_mae(
            reference_price=Decimal("100.00"),
            high_price=Decimal("102.00"),
            low_price=Decimal("99.00"),
            endpoint_price=Decimal("101.00"),
            is_long=False,
        )
        # MFE = (100 - 99) / 100 = 1%
        # MAE = (102 - 100) / 100 = 2%
        assert result.mfe_pct == Decimal("1.00")
        assert result.mae_pct == Decimal("2.00")

    def test_long_no_mfe_only_mae(self):
        """LONG 单向亏损时 MAE > MFE"""
        result = calculate_mfe_mae(
            reference_price=Decimal("100.00"),
            high_price=Decimal("100.50"),
            low_price=Decimal("98.00"),
            endpoint_price=Decimal("99.00"),
            is_long=True,
        )
        # MFE = (100.50 - 100) / 100 = 0.50%
        # MAE = (100 - 98) / 100 = 2.00%
        assert float(result.mfe_pct) == pytest.approx(0.50, rel=0.01)
        assert result.mae_pct == Decimal("2.00")


class TestPriceErrors:
    """价格误差指标（PRD 33.5.1）"""

    def test_mae_calculation(self):
        """应正确计算平均绝对误差"""
        result = calculate_price_errors(
            reference_price=Decimal("100.00"),
            predicted_price=Decimal("102.00"),
            endpoint_price=Decimal("101.00"),
        )
        # |101 - 102| = 1
        assert result.mae == Decimal("1.00")

    def test_rmse_equals_mae_single_sample(self):
        """单样本时 RMSE = MAE"""
        result = calculate_price_errors(
            reference_price=Decimal("100.00"),
            predicted_price=Decimal("102.00"),
            endpoint_price=Decimal("101.00"),
        )
        assert result.rmse == result.mae

    def test_mape_calculation(self):
        """应正确计算平均绝对百分比误差"""
        result = calculate_price_errors(
            reference_price=Decimal("100.00"),
            predicted_price=Decimal("102.00"),
            endpoint_price=Decimal("101.00"),
        )
        # |101 - 102| / 100 * 100 = 1%
        assert result.mape == Decimal("1.00")
