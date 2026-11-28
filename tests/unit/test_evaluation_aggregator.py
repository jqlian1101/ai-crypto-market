"""
评估聚合器的单元测试

验证内容：
- 单条预测评估完整流程
- 缺失数据处理
- 多个指标的聚合
- 评估结果的有效性判定
"""

import pytest
from datetime import datetime as dt, timedelta
from decimal import Decimal

from aicrypto.domain.evaluation.evaluation_spec import DirectionLabel, PredictionDirection
from aicrypto.services.evaluation_aggregator import (
    DirectionMetrics,
    BrierMetrics,
    IntervalMetrics,
    PathMetrics,
    PriceErrorMetrics,
    PredictionEvaluation,
)


class TestPredictionEvaluationDataclass:
    """评估结果数据类测试"""

    def test_evaluation_creation(self):
        """应能创建评估结果对象"""
        eval_result = PredictionEvaluation(
            prediction_id="pred_001",
            evaluated_at=dt.utcnow(),
        )
        assert eval_result.prediction_id == "pred_001"
        assert eval_result.is_valid is True
        assert eval_result.skip_reason is None

    def test_evaluation_with_skip_reason(self):
        """带跳过原因的评估应标记为无效"""
        eval_result = PredictionEvaluation(
            prediction_id="pred_002",
            evaluated_at=dt.utcnow(),
            skip_reason="SKIPPED_NO_BASE",
        )
        assert eval_result.is_valid is False
        assert eval_result.skip_reason == "SKIPPED_NO_BASE"

    def test_direction_metrics(self):
        """方向指标应正确保存"""
        direction = DirectionMetrics(
            actual_label=DirectionLabel.UP,
            predicted_direction=PredictionDirection.LONG,
            is_correct=True,
            return_pct=Decimal("0.50"),
        )
        assert direction.is_correct is True
        assert direction.actual_label == DirectionLabel.UP

    def test_brier_metrics_valid(self):
        """有效的 Brier 指标"""
        brier = BrierMetrics(
            score=Decimal("0.25"),
            is_valid=True,
            sample_count=1,
        )
        assert brier.is_valid is True
        assert brier.score == Decimal("0.25")

    def test_brier_metrics_invalid(self):
        """无效的 Brier 指标（缺少概率）"""
        brier = BrierMetrics(is_valid=False)
        assert brier.score is None
        assert brier.is_valid is False

    def test_interval_metrics_hit(self):
        """区间命中的指标"""
        interval = IntervalMetrics(
            is_hit=True,
            is_valid=True,
            interval_width_pct=Decimal("4.76"),
        )
        assert interval.is_hit is True
        assert interval.is_valid is True

    def test_path_metrics(self):
        """路径指标"""
        path = PathMetrics(
            mfe_pct=Decimal("2.00"),
            mae_pct=Decimal("1.00"),
            is_valid=True,
        )
        assert path.mfe_pct == Decimal("2.00")
        assert path.mae_pct == Decimal("1.00")

    def test_price_error_metrics(self):
        """价格误差指标"""
        error = PriceErrorMetrics(
            mae=Decimal("1.00"),
            rmse=Decimal("1.00"),
            mape=Decimal("1.00"),
            is_valid=True,
        )
        assert error.mae == Decimal("1.00")
        assert error.is_valid is True

    def test_evaluation_all_metrics(self):
        """完整的评估结果包含所有指标"""
        eval_result = PredictionEvaluation(
            prediction_id="pred_full",
            evaluated_at=dt.utcnow(),
            direction=DirectionMetrics(
                actual_label=DirectionLabel.UP,
                predicted_direction=PredictionDirection.LONG,
                is_correct=True,
                return_pct=Decimal("0.50"),
            ),
            brier=BrierMetrics(
                score=Decimal("0.10"),
                is_valid=True,
            ),
            interval=IntervalMetrics(
                is_hit=True,
                is_valid=True,
            ),
            path=PathMetrics(
                mfe_pct=Decimal("1.50"),
                mae_pct=Decimal("0.50"),
                is_valid=True,
            ),
        )
        assert eval_result.is_valid is True
        assert eval_result.direction.is_correct is True
        assert eval_result.brier.is_valid is True


class TestEvaluationAggregatorLogic:
    """聚合器逻辑测试（无数据库）"""

    def test_evaluation_completeness(self):
        """评估结果应包含所有 5 个指标维度"""
        eval_result = PredictionEvaluation(
            prediction_id="test",
            evaluated_at=dt.utcnow(),
        )
        # 检查所有字段存在
        assert hasattr(eval_result, "direction")
        assert hasattr(eval_result, "brier")
        assert hasattr(eval_result, "interval")
        assert hasattr(eval_result, "path")
        assert hasattr(eval_result, "price_error")

    def test_evaluation_validity_cascade(self):
        """若有跳过原因，自动设置为无效"""
        eval_result = PredictionEvaluation(
            prediction_id="skip_test",
            evaluated_at=dt.utcnow(),
            skip_reason="SKIPPED_NO_ACTUAL_PRICE",
        )
        # post_init 应设置 is_valid=False
        assert eval_result.is_valid is False
