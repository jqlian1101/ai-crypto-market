"""
评估口径定义的单元测试（PRD 第 33 章）

验证内容：
- 基准价新鲜度约束
- 方向标签定义与阈值
- 最小样本量门槛与状态判定
- 口径版本化
"""

from decimal import Decimal

import pytest

from aicrypto.domain.evaluation.evaluation_spec import (
    DIRECTION_THRESHOLD_PCT,
    EVALUATOR_VERSION,
    EVALUATOR_VERSION_NOTES,
    MIN_SAMPLES,
    OVERLAP_RATIO_THRESHOLD,
    REFERENCE_PRICE_MAX_STALENESS_SECONDS,
    DirectionLabel,
    EconomicIndicatorSpec,
    EvaluationSkipReason,
    PredictionDirection,
    SampleSizeStatus,
    SampleSizeThreshold,
    assess_sample_size,
    get_min_sample_threshold,
)


class TestDirectionThreshold:
    """方向阈值与标签定义（PRD 33.3）"""

    def test_direction_threshold_initial_value(self):
        """初始阈值应为 0.30%（PRD 33.3.1）"""
        assert Decimal("0.30") == DIRECTION_THRESHOLD_PCT

    def test_direction_labels_defined(self):
        """三个方向标签应明确定义"""
        assert DirectionLabel.UP == "UP"
        assert DirectionLabel.DOWN == "DOWN"
        assert DirectionLabel.FLAT == "FLAT"

    def test_prediction_directions_defined(self):
        """预测方向应包含 LONG/SHORT/NEUTRAL"""
        assert PredictionDirection.LONG == "LONG"
        assert PredictionDirection.SHORT == "SHORT"
        assert PredictionDirection.NEUTRAL == "NEUTRAL"


class TestReferencePriceConstraints:
    """基准价约束（PRD 33.2）"""

    def test_reference_price_max_staleness(self):
        """基准价最大新鲜度应为 5 秒"""
        assert REFERENCE_PRICE_MAX_STALENESS_SECONDS == 5


class TestMinSampleThresholds:
    """最小样本量门槛（PRD 33.6）"""

    def test_ratio_threshold(self):
        """比率类指标阈值：N_min=30, 2×N_min=60"""
        threshold = MIN_SAMPLES["ratio"]
        assert threshold.insufficient == 30
        assert threshold.low_confidence == 60

    def test_direction_accuracy_threshold(self):
        """方向精度阈值：N_min=50"""
        threshold = MIN_SAMPLES["direction_accuracy"]
        assert threshold.insufficient == 50

    def test_brier_ece_threshold(self):
        """Brier/ECE 阈值：N_min=100"""
        threshold = MIN_SAMPLES["brier_ece"]
        assert threshold.insufficient == 100
        assert threshold.low_confidence == 200

    def test_economic_threshold(self):
        """经济性指标阈值：N_min=100"""
        threshold = MIN_SAMPLES["economic"]
        assert threshold.insufficient == 100

    def test_get_min_sample_threshold_valid(self):
        """获取已知指标的阈值"""
        ratio_threshold = get_min_sample_threshold("ratio")
        assert ratio_threshold.insufficient == 30

    def test_get_min_sample_threshold_invalid(self):
        """获取未知指标应抛出错误"""
        with pytest.raises(ValueError, match="Unknown metric type"):
            get_min_sample_threshold("unknown_metric")


class TestSampleSizeAssessment:
    """样本量评估（PRD 33.6.2）"""

    def test_insufficient_sample(self):
        """样本 < N_min 时返回 INSUFFICIENT"""
        status = assess_sample_size(10, "ratio")  # N=10 < N_min=30
        assert status == SampleSizeStatus.INSUFFICIENT

    def test_low_confidence_sample(self):
        """N_min ≤ 样本 < 2×N_min 时返回 LOW_CONFIDENCE"""
        status = assess_sample_size(40, "ratio")  # 30 ≤ 40 < 60
        assert status == SampleSizeStatus.LOW_CONFIDENCE

    def test_sufficient_sample(self):
        """样本 ≥ 2×N_min 时返回 SUFFICIENT"""
        status = assess_sample_size(100, "ratio")  # 100 ≥ 60
        assert status == SampleSizeStatus.SUFFICIENT

    def test_brier_insufficient(self):
        """Brier 样本 < 100 返回 INSUFFICIENT"""
        status = assess_sample_size(50, "brier_ece")
        assert status == SampleSizeStatus.INSUFFICIENT

    def test_brier_sufficient(self):
        """Brier 样本 ≥ 200 返回 SUFFICIENT"""
        status = assess_sample_size(200, "brier_ece")
        assert status == SampleSizeStatus.SUFFICIENT


class TestEvaluatorVersion:
    """口径版本化（PRD 33.8）"""

    def test_evaluator_version_format(self):
        """口径版本应遵循语义化版本号"""
        assert EVALUATOR_VERSION.startswith("v")
        parts = EVALUATOR_VERSION[1:].split(".")
        assert len(parts) == 3  # major.minor.patch
        for part in parts:
            assert part.isdigit()

    def test_evaluator_version_notes_exist(self):
        """当前版本应有说明注记"""
        assert EVALUATOR_VERSION in EVALUATOR_VERSION_NOTES
        notes = EVALUATOR_VERSION_NOTES[EVALUATOR_VERSION]
        assert isinstance(notes, str)
        assert len(notes) > 0

    def test_initial_version_is_v1_0_0(self):
        """初始版本应为 v1.0.0"""
        assert EVALUATOR_VERSION == "v1.0.0"


class TestOverlapDetection:
    """重叠窗口去重（PRD 33.7）"""

    def test_overlap_threshold_fifty_percent(self):
        """重叠判定阈值应为 50%"""
        assert Decimal("0.50") == OVERLAP_RATIO_THRESHOLD


class TestEvaluationSkipReasons:
    """评估跳过原因"""

    def test_skip_reasons_defined(self):
        """常见跳过原因应明确定义"""
        assert EvaluationSkipReason.NO_REFERENCE_PRICE == "SKIPPED_NO_BASE"
        assert EvaluationSkipReason.NO_ACTUAL_PRICE == "SKIPPED_NO_OUTCOME"
        assert EvaluationSkipReason.INSUFFICIENT_DATA == "SKIPPED_INSUFFICIENT_DATA"


class TestEconomicIndicators:
    """双轨经济性指标（PRD 33.9）"""

    def test_economic_indicator_spec_creation(self):
        """应能创建经济性指标规范"""
        spec = EconomicIndicatorSpec()
        assert "净盈亏" in spec.net_return
        assert "Σ成本" in spec.cost_ratio
        # PRD 33.9：Sharpe = mean(r)/std(r)，按每笔交易收益、不年化
        assert "mean(r) / std(r)" in spec.sharpe_ratio
        assert "不年化" in spec.sharpe_ratio

    def test_no_annualization_enforcement(self):
        """经济性指标应不年化（PRD 33.9「口径要点」第 1 条）"""
        from aicrypto.domain.evaluation.evaluation_spec import ECONOMIC_INDICATORS_NO_ANNUALIZATION

        assert ECONOMIC_INDICATORS_NO_ANNUALIZATION is True


class TestSampleSizeThresholdNamedTuple:
    """样本量阈值数据结构"""

    def test_named_tuple_structure(self):
        """SampleSizeThreshold 应含 insufficient 和 low_confidence 两个字段"""
        threshold = SampleSizeThreshold(insufficient=30, low_confidence=60)
        assert threshold.insufficient == 30
        assert threshold.low_confidence == 60

    def test_named_tuple_immutable(self):
        """SampleSizeThreshold 应不可变"""
        threshold = SampleSizeThreshold(insufficient=30, low_confidence=60)
        with pytest.raises(AttributeError):
            threshold.insufficient = 50


class TestBrierScoreBaseline:
    """Brier Score 基准（PRD 33.4.2）"""

    def test_brier_baseline_constant_prediction(self):
        """恒定预测 0.5 时的 Brier 值应为 0.25（范围 [0,1]）"""
        from aicrypto.domain.evaluation.evaluation_spec import BRIER_SCORE_BRIER_THRESHOLD

        assert Decimal("0.25") == BRIER_SCORE_BRIER_THRESHOLD
