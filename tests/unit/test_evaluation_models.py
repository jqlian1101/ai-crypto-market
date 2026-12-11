"""
评估表模型的单元测试

验证内容：
- Signal、Prediction、AnomalyEvaluation ORM 模型
- 表结构与约束
- 外键关系
"""

from sqlalchemy import inspect

from aicrypto.infrastructure.database.models.evaluation import (
    AnomalyEvaluation,
    Prediction,
    Signal,
)


def _check_names(model: type) -> set[str]:
    """CHECK 约束名。约束挂在 ``Table`` 上，而非 Mapper（``inspect`` 的返回值）。"""
    from sqlalchemy import CheckConstraint

    return {
        c.name for c in model.__table__.constraints if isinstance(c, CheckConstraint) and c.name
    }


class TestSignalModel:
    """Signal 表模型测试"""

    def test_signal_table_name(self):
        """表名应为 'signals'"""
        assert Signal.__tablename__ == "signals"

    def test_signal_primary_key(self):
        """主键应为 signal_id"""
        mapper = inspect(Signal)
        pk_cols = [col.name for col in mapper.primary_key]
        assert pk_cols == ["signal_id"]

    def test_signal_columns_exist(self):
        """应含必要列"""
        mapper = inspect(Signal)
        col_names = [col.name for col in mapper.columns]
        assert "signal_id" in col_names
        assert "snapshot_id" in col_names
        assert "rule_id" in col_names
        assert "symbol" in col_names
        assert "market_type" in col_names
        assert "reference_price" in col_names
        assert "direction" in col_names

    def test_signal_indices(self):
        """应含必要索引"""
        indices = {idx.name for idx in Signal.__table__.indexes}
        assert "idx_signals_symbol_published" in indices
        assert "idx_signals_rule_window" in indices

    def test_signal_check_constraints(self):
        """应含 market_type 和 direction 的 CHECK 约束"""
        constraints = _check_names(Signal)
        assert "ck_signals_market_type" in constraints
        assert "ck_signals_direction" in constraints
        assert "ck_signals_confidence_range" in constraints


class TestPredictionModel:
    """Prediction 表模型测试"""

    def test_prediction_table_name(self):
        """表名应为 'predictions'"""
        assert Prediction.__tablename__ == "predictions"

    def test_prediction_primary_key(self):
        """主键应为 prediction_id"""
        mapper = inspect(Prediction)
        pk_cols = [col.name for col in mapper.primary_key]
        assert pk_cols == ["prediction_id"]

    def test_prediction_foreign_key(self):
        """应含指向 analysis_runs 的外键（命名与迁移 0013 一致）"""
        fks = {c.name for c in Prediction.__table__.foreign_key_constraints}
        assert "fk_predictions_analysis_run" in fks

    def test_prediction_columns_exist(self):
        """应含必要列"""
        mapper = inspect(Prediction)
        col_names = [col.name for col in mapper.columns]
        assert "prediction_id" in col_names
        assert "analysis_run_id" in col_names
        assert "symbol" in col_names
        assert "direction" in col_names
        assert "evaluation_status" in col_names
        assert "is_expired" in col_names

    def test_prediction_indices(self):
        """应含必要索引"""
        indices = {idx.name for idx in Prediction.__table__.indexes}
        assert "idx_predictions_symbol_expiry" in indices
        assert "idx_predictions_expired" in indices

    def test_prediction_check_constraints(self):
        """应含 direction 和 evaluation_status 的 CHECK 约束"""
        constraints = _check_names(Prediction)
        assert "ck_predictions_direction" in constraints
        assert "ck_predictions_eval_status" in constraints


class TestAnomalyEvaluationModel:
    """AnomalyEvaluation 表模型测试"""

    def test_anomaly_evaluation_table_name(self):
        """表名应为 'anomaly_evaluations'"""
        assert AnomalyEvaluation.__tablename__ == "anomaly_evaluations"

    def test_anomaly_evaluation_primary_key(self):
        """主键应为 evaluation_id"""
        mapper = inspect(AnomalyEvaluation)
        pk_cols = [col.name for col in mapper.primary_key]
        assert pk_cols == ["evaluation_id"]

    def test_anomaly_evaluation_columns_exist(self):
        """应含必要列"""
        mapper = inspect(AnomalyEvaluation)
        col_names = [col.name for col in mapper.columns]
        assert "evaluation_id" in col_names
        assert "rule_id" in col_names
        assert "symbol" in col_names
        assert "market_type" in col_names
        assert "accuracy" in col_names
        assert "is_insufficient_sample" in col_names
        assert "evaluator_version" in col_names
        # 事后表现口径：horizon 与规则版本各自成组，迁移 0018
        assert "horizon" in col_names
        assert "rule_version" in col_names

    def test_anomaly_evaluation_unique_group_window_constraint(self):
        """(rule, version, symbol, market, horizon, window) 唯一约束，防重复计数。"""
        from sqlalchemy import UniqueConstraint

        names = {
            c.name
            for c in AnomalyEvaluation.__table__.constraints
            if isinstance(c, UniqueConstraint)
        }
        assert "uq_anomaly_eval_group_window" in names

    def test_anomaly_evaluation_indices(self):
        """应含必要索引"""
        indices = {idx.name for idx in AnomalyEvaluation.__table__.indexes}
        assert "idx_anomaly_eval_rule_symbol_window" in indices

    def test_anomaly_evaluation_check_constraints(self):
        """应含 market_type 和 confidence_level 的 CHECK 约束"""
        constraints = _check_names(AnomalyEvaluation)
        assert "ck_anomaly_eval_market_type" in constraints
        assert "ck_anomaly_eval_confidence" in constraints


class TestSignalNumericTypes:
    """Signal 表的数值类型验证"""

    def test_reference_price_numeric_precision(self):
        """reference_price 应为 Numeric(20, 8)"""
        mapper = inspect(Signal)
        ref_price = mapper.columns["reference_price"]
        # SQLAlchemy 的 Numeric 类型有 precision 和 scale 属性
        assert ref_price.type.precision == 20
        assert ref_price.type.scale == 8

    def test_confidence_numeric_precision(self):
        """confidence 应为 Numeric(5, 4)（0-1 范围）"""
        mapper = inspect(Signal)
        confidence = mapper.columns["confidence"]
        assert confidence.type.precision == 5
        assert confidence.type.scale == 4


class TestPredictionNumericTypes:
    """Prediction 表的数值类型验证"""

    def test_probability_numeric_precision(self):
        """概率列应为 Numeric(5, 4)"""
        mapper = inspect(Prediction)
        for col_name in ["probability_up", "probability_down", "probability_flat"]:
            col = mapper.columns[col_name]
            if col.type is not None and hasattr(col.type, "precision"):
                assert col.type.precision == 5
                assert col.type.scale == 4


class TestTablesRelationships:
    """表之间的关系验证"""

    def test_prediction_references_analysis_run(self):
        """Prediction 应通过外键引用 analysis_runs.run_id（关系属性非必需）"""
        fks = list(Prediction.__table__.foreign_keys)
        targets = {fk.target_fullname for fk in fks}
        assert "analysis_runs.run_id" in targets
