"""评估查询/聚合服务单元测试（P7 评估链路第一阶段）。

覆盖 ``services/evaluation_api.py`` 与
``services/batch_evaluation.py::aggregate_metrics_by_group``：

- agent 元数据派生（analysis_run → report.agent_run_ids → AgentRun）与缺失退化；
- 准确率分组排序与样本量状态；
- Brier 时间桶取整、有效样本过滤与均值；
- 资产热力图长表结构；
- 数据库异常**向上抛出**（不得静默返回空）；
- 分组聚合的 agent / model / symbol / rule 维度与未知维度报错。

数据库用最小的 Fake Session（只实现 ``execute``），无需真实数据库。
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest

from aicrypto.common.errors import AICryptoError
from aicrypto.services.batch_evaluation import BatchEvaluationService
from aicrypto.services.evaluation_api import (
    EvaluationApiService,
    PredictionEvaluationRow,
    aggregate_accuracy_by_agent,
    aggregate_asset_heatmap,
    aggregate_brier_buckets,
    derive_agent_metadata,
    floor_time_bucket,
    sample_status,
)

UTC = dt.UTC
NOW = dt.datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


# ============================================================================
# Fake Session
# ============================================================================


class _FakeResult:
    def __init__(self, rows: list) -> None:
        self._rows = rows

    def all(self) -> list:
        return self._rows

    def scalars(self) -> _FakeResult:
        return self

    def __iter__(self):
        return iter(self._rows)


class _FakeSession:
    """按调用顺序返回预置结果；``error`` 非空时第一次 execute 即抛出。"""

    def __init__(self, results: list[list] | None = None, error: Exception | None = None) -> None:
        self._results = list(results or [])
        self._error = error
        self.executed = 0

    def execute(self, _stmt) -> _FakeResult:
        self.executed += 1
        if self._error is not None:
            raise self._error
        if self._results:
            return _FakeResult(self._results.pop(0))
        return _FakeResult([])


class _RawRow:
    """模拟 ``select(...)`` 返回的行对象。"""

    def __init__(
        self,
        *,
        prediction_id: str = "pred-1",
        evaluated_at: dt.datetime = NOW,
        direction_is_correct: bool | None = True,
        brier_score: Decimal | None = Decimal("0.2"),
        brier_is_valid: bool = True,
        symbol: str | None = "BTCUSDT",
        analysis_run_id: str | None = "run-1",
        agent_run_ids: list[str] | None = None,
    ) -> None:
        self.prediction_id = prediction_id
        self.evaluated_at = evaluated_at
        self.direction_is_correct = direction_is_correct
        self.brier_score = brier_score
        self.brier_is_valid = brier_is_valid
        self.symbol = symbol
        self.analysis_run_id = analysis_run_id
        self.agent_run_ids = agent_run_ids


def _row(
    *,
    agent_id: str = "agent-a",
    model_name: str = "model-a",
    symbol: str | None = "BTCUSDT",
    correct: bool | None = True,
    brier: Decimal | None = Decimal("0.2"),
    brier_valid: bool = True,
    evaluated_at: dt.datetime = NOW,
) -> PredictionEvaluationRow:
    return PredictionEvaluationRow(
        prediction_id=f"pred-{agent_id}-{evaluated_at.isoformat()}",
        evaluated_at=evaluated_at,
        agent_id=agent_id,
        model_name=model_name,
        symbol=symbol,
        direction_is_correct=correct,
        brier_score=brier,
        brier_is_valid=brier_valid,
    )


# ============================================================================
# 元数据派生
# ============================================================================


class TestDeriveAgentMetadata:
    def test_uses_first_resolvable_agent_run(self) -> None:
        runs = {"run-a": ("master", "gpt-x"), "run-b": ("reviewer", "gpt-y")}
        assert derive_agent_metadata("arun-1", ["missing", "run-b", "run-a"], runs) == (
            "reviewer",
            "gpt-y",
        )

    def test_missing_report_falls_back_to_analysis_run_id(self) -> None:
        assert derive_agent_metadata("arun-1", None, {}) == ("arun-1", "unknown")

    def test_missing_everything_uses_unknown(self) -> None:
        assert derive_agent_metadata(None, [], {}) == ("unknown", "unknown")

    def test_agent_run_ids_without_matching_rows_fall_back(self) -> None:
        assert derive_agent_metadata("arun-1", ["run-x"], {}) == ("arun-1", "unknown")


# ============================================================================
# 样本量状态
# ============================================================================


class TestSampleStatus:
    @pytest.mark.parametrize(
        ("n", "expected"),
        [
            (0, "INSUFFICIENT"),
            (9, "INSUFFICIENT"),
            (10, "LOW_CONFIDENCE"),
            (29, "LOW_CONFIDENCE"),
            (30, "SUFFICIENT"),
            (100, "SUFFICIENT"),
        ],
    )
    def test_thresholds(self, n: int, expected: str) -> None:
        assert sample_status(n) == expected


# ============================================================================
# 准确率聚合
# ============================================================================


class TestAggregateAccuracyByAgent:
    def test_sorted_by_accuracy_desc(self) -> None:
        rows = [
            _row(agent_id="low", correct=False),
            _row(agent_id="high", correct=True),
            _row(agent_id="high", correct=True),
        ]
        groups = aggregate_accuracy_by_agent(rows)
        assert [g.agent_id for g in groups] == ["high", "low"]
        assert groups[0].accuracy_pct == Decimal(100)
        assert groups[1].accuracy_pct == Decimal(0)

    def test_ignores_rows_without_direction_result(self) -> None:
        rows = [_row(agent_id="a", correct=None), _row(agent_id="a", correct=True)]
        groups = aggregate_accuracy_by_agent(rows)
        assert len(groups) == 1
        assert groups[0].sample_size == 1

    def test_model_name_is_most_frequent(self) -> None:
        rows = [
            _row(agent_id="a", model_name="m1"),
            _row(agent_id="a", model_name="m1"),
            _row(agent_id="a", model_name="m2"),
        ]
        assert aggregate_accuracy_by_agent(rows)[0].model_name == "m1"

    def test_tie_breaks_by_sample_size_then_id(self) -> None:
        rows = [
            _row(agent_id="b", correct=True),
            _row(agent_id="a", correct=True),
            _row(agent_id="c", correct=True),
            _row(agent_id="c", correct=True),
        ]
        groups = aggregate_accuracy_by_agent(rows)
        assert [g.agent_id for g in groups] == ["c", "a", "b"]

    def test_empty_input(self) -> None:
        assert aggregate_accuracy_by_agent([]) == []


# ============================================================================
# Brier 时间桶
# ============================================================================


class TestFloorTimeBucket:
    def test_floors_to_interval(self) -> None:
        moment = dt.datetime(2026, 12, 10, 12, 45, 30, tzinfo=UTC)
        assert floor_time_bucket(moment, 1) == dt.datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
        assert floor_time_bucket(moment, 2) == dt.datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
        assert floor_time_bucket(moment, 6) == dt.datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
        assert floor_time_bucket(moment, 24) == dt.datetime(2026, 12, 10, 0, tzinfo=UTC)

    def test_rejects_non_positive_interval(self) -> None:
        with pytest.raises(ValueError):
            floor_time_bucket(NOW, 0)


class TestAggregateBrierBuckets:
    def test_averages_valid_samples_per_bucket(self) -> None:
        rows = [
            _row(brier=Decimal("0.2"), evaluated_at=dt.datetime(2026, 12, 10, 0, 10, tzinfo=UTC)),
            _row(brier=Decimal("0.4"), evaluated_at=dt.datetime(2026, 12, 10, 0, 50, tzinfo=UTC)),
            _row(brier=Decimal("0.9"), evaluated_at=dt.datetime(2026, 12, 10, 2, 5, tzinfo=UTC)),
        ]
        buckets = aggregate_brier_buckets(rows, interval_hours=2)
        assert len(buckets) == 2
        assert buckets[0].bucket_start == dt.datetime(2026, 12, 10, 0, tzinfo=UTC)
        assert buckets[0].brier_score == Decimal("0.3")
        assert buckets[0].sample_count == 2
        assert buckets[0].is_valid is True
        assert buckets[1].brier_score == Decimal("0.9")

    def test_skips_invalid_or_missing_brier(self) -> None:
        rows = [
            _row(brier=None, brier_valid=True),
            _row(brier=Decimal("0.5"), brier_valid=False),
            _row(brier=Decimal("0.1"), brier_valid=True),
        ]
        buckets = aggregate_brier_buckets(rows, interval_hours=1)
        assert len(buckets) == 1
        assert buckets[0].sample_count == 1
        assert buckets[0].brier_score == Decimal("0.1")

    def test_sorted_by_time(self) -> None:
        rows = [
            _row(evaluated_at=dt.datetime(2026, 12, 10, 5, tzinfo=UTC)),
            _row(evaluated_at=dt.datetime(2026, 12, 10, 1, tzinfo=UTC)),
        ]
        buckets = aggregate_brier_buckets(rows, interval_hours=1)
        assert [b.bucket_start.hour for b in buckets] == [1, 5]


# ============================================================================
# 资产热力图
# ============================================================================


class TestAggregateAssetHeatmap:
    def test_long_table_structure(self) -> None:
        rows = [
            _row(symbol="BTCUSDT", agent_id="a", correct=True),
            _row(symbol="BTCUSDT", agent_id="a", correct=False),
            _row(symbol="ETHUSDT", agent_id="b", correct=True),
        ]
        result = aggregate_asset_heatmap(rows)
        assert result["symbols"] == ["BTCUSDT", "ETHUSDT"]
        assert result["agents"] == ["a", "b"]
        assert result["data"] == [
            {"symbol": "BTCUSDT", "agent": "a", "accuracy": 0.5},
            {"symbol": "ETHUSDT", "agent": "b", "accuracy": 1.0},
        ]

    def test_skips_missing_symbol_or_direction(self) -> None:
        rows = [
            _row(symbol=None, correct=True),
            _row(symbol="BTCUSDT", correct=None),
        ]
        assert aggregate_asset_heatmap(rows) == {"symbols": [], "agents": [], "data": []}


# ============================================================================
# EvaluationApiService：查询
# ============================================================================


class TestAccuracyRankingService:
    def test_ranking_uses_derived_metadata(self, frozen_clock) -> None:
        raw = [
            _RawRow(prediction_id="p1", agent_run_ids=["run-a"]),
            _RawRow(prediction_id="p2", direction_is_correct=False, agent_run_ids=["run-a"]),
            _RawRow(prediction_id="p3", agent_run_ids=["run-b"]),
            _RawRow(prediction_id="p4", analysis_run_id="arun-x", agent_run_ids=None),
        ]
        db = _FakeSession(
            results=[
                raw,
                [("run-a", "master", "model-master"), ("run-b", "reviewer", "model-rev")],
            ]
        )

        items = EvaluationApiService.get_prediction_accuracy_ranking(db, limit=10)

        by_agent = {item.agent_id: item for item in items}
        assert set(by_agent) == {"master", "reviewer", "arun-x"}
        assert by_agent["master"].sample_size == 2
        assert by_agent["master"].accuracy_pct == pytest.approx(50.0)
        assert by_agent["master"].model_name == "model-master"
        assert by_agent["arun-x"].model_name == "unknown"
        # 100% 组排在 50% 之前；同率按 agent_id 稳定排序。
        assert items[-1].agent_id == "master"
        assert {items[0].agent_id, items[1].agent_id} == {"arun-x", "reviewer"}
        assert [item.rank for item in items] == [1, 2, 3]

    def test_limit_and_rank_contiguity(self, frozen_clock) -> None:
        raw = [_RawRow(prediction_id=f"p{i}", agent_run_ids=[f"run-{i}"]) for i in range(5)]
        agent_rows = [(f"run-{i}", f"agent-{i}", "m") for i in range(5)]
        db = _FakeSession(results=[raw, agent_rows])

        items = EvaluationApiService.get_prediction_accuracy_ranking(db, limit=2)
        assert [item.rank for item in items] == [1, 2]

    def test_sample_status_and_can_rank(self, frozen_clock) -> None:
        raw = [_RawRow(prediction_id=f"p{i}") for i in range(30)]
        db = _FakeSession(results=[raw])

        items = EvaluationApiService.get_prediction_accuracy_ranking(db, limit=10)
        assert len(items) == 1
        assert items[0].sample_size == 30
        assert items[0].status == "SUFFICIENT"
        assert items[0].can_rank is True

    def test_empty_result_is_not_hardcoded(self, frozen_clock) -> None:
        db = _FakeSession(results=[[]])
        assert EvaluationApiService.get_prediction_accuracy_ranking(db) == []


class TestBrierTimeseriesService:
    def test_filters_by_agent_and_buckets(self, frozen_clock) -> None:
        raw = [
            _RawRow(prediction_id="p1", brier_score=Decimal("0.2"), agent_run_ids=["run-a"]),
            _RawRow(prediction_id="p2", brier_score=Decimal("0.4"), agent_run_ids=["run-a"]),
            _RawRow(prediction_id="p3", brier_score=Decimal("0.9"), agent_run_ids=["run-b"]),
            _RawRow(
                prediction_id="p4",
                brier_score=Decimal("0.1"),
                brier_is_valid=False,
                agent_run_ids=["run-a"],
            ),
        ]
        db = _FakeSession(results=[raw, [("run-a", "master", "m-a"), ("run-b", "other", "m-b")]])

        points = EvaluationApiService.get_brier_score_timeseries(
            db, agent_id="master", interval_hours=1
        )

        assert len(points) == 1
        assert points[0].agent_id == "master"
        assert points[0].sample_count == 2
        assert points[0].brier_score == pytest.approx(0.3)
        assert points[0].is_valid is True

    def test_invalid_brier_does_not_create_bucket(self, frozen_clock) -> None:
        raw = [_RawRow(prediction_id="p1", brier_is_valid=False, agent_run_ids=["run-a"])]
        db = _FakeSession(results=[raw, [("run-a", "master", "m-a")]])
        assert EvaluationApiService.get_brier_score_timeseries(db, agent_id="master") == []


class TestHeatmapService:
    def test_returns_long_table(self, frozen_clock) -> None:
        raw = [
            _RawRow(prediction_id="p1", symbol="BTCUSDT", agent_run_ids=["run-a"]),
            _RawRow(
                prediction_id="p2",
                symbol="BTCUSDT",
                direction_is_correct=False,
                agent_run_ids=["run-a"],
            ),
        ]
        db = _FakeSession(results=[raw, [("run-a", "master", "m-a")]])

        result = EvaluationApiService.get_asset_performance_heatmap(db)

        assert result["symbols"] == ["BTCUSDT"]
        assert result["agents"] == ["master"]
        assert result["data"] == [{"symbol": "BTCUSDT", "agent": "master", "accuracy": 0.5}]


class TestRuleEffectivenessRanking:
    def test_horizons_are_separate_rank_rows(self, frozen_clock) -> None:
        """同一规则的 1h / 4h 各占一行，准确率不跨 horizon 混合。"""
        rows = [
            ("PRICE_PCT_5M", "1h", 10, 8, 10),
            ("PRICE_PCT_5M", "4h", 10, 4, 10),
        ]
        db = _FakeSession(results=[rows])

        items = EvaluationApiService.get_rule_effectiveness_ranking(db, limit=10)

        by_horizon = {item.horizon: item for item in items}
        assert set(by_horizon) == {"1h", "4h"}
        assert by_horizon["1h"].accuracy_pct == pytest.approx(80.0)
        assert by_horizon["4h"].accuracy_pct == pytest.approx(40.0)
        assert [item.rank for item in items] == [1, 2]

    def test_insufficient_sample_has_no_accuracy_and_cannot_rank(self, frozen_clock) -> None:
        db = _FakeSession(results=[[("RULE_A", "1h", 3, 2, 2)]])

        (item,) = EvaluationApiService.get_rule_effectiveness_ranking(db)

        # PRD 33.6.2：样本不足时不显示百分比，只保留计数。
        assert item.accuracy_pct is None
        assert item.correct_count == 2
        assert item.sample_size == 2
        assert item.can_rank is False
        assert item.status == "INSUFFICIENT"

    def test_zero_sample_accuracy_is_null(self, frozen_clock) -> None:
        db = _FakeSession(results=[[("RULE_A", "1h", 5, 0, 0)]])

        (item,) = EvaluationApiService.get_rule_effectiveness_ranking(db)

        assert item.accuracy_pct is None
        assert item.triggered_count == 5

    def test_sufficient_sample_can_rank(self, frozen_clock) -> None:
        db = _FakeSession(results=[[("RULE_A", "1h", 40, 30, 40)]])

        (item,) = EvaluationApiService.get_rule_effectiveness_ranking(db)

        assert item.status == "SUFFICIENT"
        assert item.can_rank is True


class TestDatabaseErrorsAreNotSwallowed:
    """DB 异常必须向上抛出，不能静默返回空。"""

    def test_accuracy_ranking_raises(self, frozen_clock) -> None:
        db = _FakeSession(error=RuntimeError("boom"))
        with pytest.raises(AICryptoError):
            EvaluationApiService.get_prediction_accuracy_ranking(db)

    def test_brier_timeseries_raises(self, frozen_clock) -> None:
        db = _FakeSession(error=RuntimeError("boom"))
        with pytest.raises(AICryptoError):
            EvaluationApiService.get_brier_score_timeseries(db, agent_id="master")

    def test_heatmap_raises(self, frozen_clock) -> None:
        db = _FakeSession(error=RuntimeError("boom"))
        with pytest.raises(AICryptoError):
            EvaluationApiService.get_asset_performance_heatmap(db)

    def test_rule_effectiveness_raises(self, frozen_clock) -> None:
        """规则排行曾 ``return []`` 吞掉异常：DB 故障被渲染成「没有规则」，
        用户看到的是一张空榜单而不是错误。必须与其它三个查询口径一致地抛出。"""
        db = _FakeSession(error=RuntimeError("boom"))
        with pytest.raises(AICryptoError):
            EvaluationApiService.get_rule_effectiveness_ranking(db)


# ============================================================================
# aggregate_metrics_by_group
# ============================================================================


class TestAggregateMetricsByGroup:
    def test_unknown_group_by_raises(self) -> None:
        with pytest.raises(ValueError):
            BatchEvaluationService.aggregate_metrics_by_group(_FakeSession(), group_by="nope")

    @pytest.mark.parametrize("group_by", ["agent", "model", "symbol"])
    def test_prediction_dimensions(self, frozen_clock, group_by: str) -> None:
        rows = [
            _row(
                agent_id="a", model_name="m1", symbol="BTCUSDT", correct=True, brier=Decimal("0.2")
            ),
            _row(
                agent_id="a", model_name="m1", symbol="BTCUSDT", correct=False, brier=Decimal("0.4")
            ),
            _row(
                agent_id="b",
                model_name="m2",
                symbol="ETHUSDT",
                correct=True,
                brier=None,
                brier_valid=False,
            ),
        ]
        db = _FakeSession()

        from unittest.mock import patch

        with patch.object(
            EvaluationApiService,
            "_load_prediction_evaluation_rows",
            return_value=rows,
        ):
            result = BatchEvaluationService.aggregate_metrics_by_group(db, group_by=group_by)

        assert result["group_by"] == group_by
        groups = {g["key"]: g for g in result["groups"]}
        if group_by == "agent":
            assert set(groups) == {"a", "b"}
            assert groups["a"]["sample_size"] == 2
            assert groups["a"]["correct_count"] == 1
            assert groups["a"]["accuracy_pct"] == pytest.approx(50.0)
            assert groups["a"]["brier_score"] == pytest.approx(0.3)
            assert groups["b"]["brier_score"] is None
        elif group_by == "model":
            assert set(groups) == {"m1", "m2"}
        else:
            assert set(groups) == {"BTCUSDT", "ETHUSDT"}

    def test_rule_dimension_from_anomaly_evaluations(self, frozen_clock) -> None:
        # 每行是 (rule_id, horizon, triggered, correct, samples)：horizon 各自成组。
        rule_rows = [
            ("RULE_A", "1h", 10, 8, 10),
            ("RULE_A", "4h", 10, 4, 10),
            ("RULE_B", "1h", 4, 1, 4),
        ]
        db = _FakeSession(results=[rule_rows])

        result = BatchEvaluationService.aggregate_metrics_by_group(db, group_by="rule")

        groups = {g["key"]: g for g in result["groups"]}
        assert groups["RULE_A@1h"]["accuracy_pct"] == pytest.approx(80.0)
        assert groups["RULE_A@4h"]["accuracy_pct"] == pytest.approx(40.0)
        assert groups["RULE_A@1h"]["triggered_count"] == 10
        assert groups["RULE_A@1h"]["sample_size"] == 10
        assert groups["RULE_B@1h"]["accuracy_pct"] == pytest.approx(25.0)
        assert groups["RULE_B@1h"]["brier_score"] is None

    def test_status_thresholds(self, frozen_clock) -> None:
        rows = [_row(agent_id="big") for _ in range(30)] + [_row(agent_id="mid") for _ in range(10)]
        from unittest.mock import patch

        with patch.object(
            EvaluationApiService,
            "_load_prediction_evaluation_rows",
            return_value=rows,
        ):
            result = BatchEvaluationService.aggregate_metrics_by_group(_FakeSession())

        groups = {g["key"]: g for g in result["groups"]}
        assert groups["big"]["status"] == "SUFFICIENT"
        assert groups["mid"]["status"] == "LOW_CONFIDENCE"

    def test_db_error_raises(self, frozen_clock) -> None:
        db = _FakeSession(error=RuntimeError("boom"))
        with pytest.raises(AICryptoError):
            BatchEvaluationService.aggregate_metrics_by_group(db, group_by="rule")
