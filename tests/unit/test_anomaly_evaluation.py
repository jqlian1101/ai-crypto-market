"""anomaly_evaluations 最小生产写入闭环单元测试。

覆盖 ``BatchEvaluationService.evaluate_anomaly_rules``：

- 空数据：不写任何行；
- 聚合字段：按 (rule_id, symbol, market_type) 分组，triggered 来自 anomaly_events；
- 不虚构准确率：无事后方向数据时 accuracy=None、sample_size=0、
  skipped_count=triggered_count、confidence_level=INSUFFICIENT；
- 幂等：同一窗口重复执行 upsert 同一 evaluation_id，不新增行；
- 窗口过滤：只统计 [window_start, window_end) 内 detected_at 的事件；
- 数据库异常向上抛出，不被吞掉。

数据库用最小 Fake Session（``execute`` / ``get`` / ``add``），无需真实数据库。
"""

from __future__ import annotations

import datetime as dt
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.dialects import postgresql

from aicrypto.common.clock import FrozenClock, reset_clock, set_clock
from aicrypto.domain.evaluation.evaluation_spec import EVALUATOR_VERSION
from aicrypto.infrastructure.database.models.evaluation import AnomalyEvaluation
from aicrypto.services.batch_evaluation import (
    ANOMALY_EVALUATION_WINDOW_DAYS,
    BatchEvaluationService,
    _anomaly_evaluation_id,
    _anomaly_evaluation_window,
)

UTC = dt.UTC
AS_OF = dt.datetime(2026, 12, 10, 15, 52, tzinfo=UTC)
# 对齐后的窗口：[2026-12-03T00:00Z, 2026-12-10T00:00Z)
WINDOW_START = dt.datetime(2026, 12, 3, tzinfo=UTC)
WINDOW_END = dt.datetime(2026, 12, 10, tzinfo=UTC)


# ============================================================================
# Fake Session
# ============================================================================


class _FakeResult:
    def __init__(self, rows: list) -> None:
        self._rows = rows

    def all(self) -> list:
        return self._rows


class _FakeSession:
    """只实现本服务用到的 ``execute`` / ``get`` / ``add``。

    - ``rows``：分组查询返回的行（按调用顺序弹出）；
    - ``existing``：``evaluation_id -> AnomalyEvaluation``，模拟已有行；
    - ``error``：非空时第一次 ``execute`` 即抛出。
    """

    def __init__(
        self,
        rows: list[list] | None = None,
        existing: dict[str, AnomalyEvaluation] | None = None,
        error: Exception | None = None,
    ) -> None:
        self._rows = list(rows or [])
        self.existing = dict(existing or {})
        self._error = error
        self.executed: list = []
        self.added: list = []

    def execute(self, stmt):
        self.executed.append(stmt)
        if self._error is not None:
            raise self._error
        return _FakeResult(self._rows.pop(0) if self._rows else [])

    def get(self, _model, key):
        return self.existing.get(key)

    def add(self, obj) -> None:
        self.added.append(obj)
        if isinstance(obj, AnomalyEvaluation):
            self.existing[obj.evaluation_id] = obj


def _existing(**overrides) -> AnomalyEvaluation:
    values = {
        "evaluation_id": _anomaly_evaluation_id(
            rule_id="PRICE_PCT_5M",
            symbol="BTCUSDT",
            market_type="USDM_FUTURES",
            window_start=WINDOW_START,
            window_end=WINDOW_END,
        ),
        "rule_id": "PRICE_PCT_5M",
        "symbol": "BTCUSDT",
        "market_type": "USDM_FUTURES",
        "window_start": WINDOW_START,
        "window_end": WINDOW_END,
        "triggered_count": 1,
        "correct_count": 0,
        "skipped_count": 1,
        "accuracy": None,
        "sample_size": 0,
        "is_insufficient_sample": True,
        "confidence_level": "INSUFFICIENT",
        "evaluator_version": "v0.0.1",
        "created_at": WINDOW_END,
    }
    values.update(overrides)
    return AnomalyEvaluation(**values)


@pytest.fixture
def frozen_as_of():
    clock = FrozenClock(AS_OF)
    set_clock(clock)
    yield clock
    reset_clock()


# ============================================================================
# 窗口与 ID
# ============================================================================


class TestWindowAndId:
    def test_window_aligned_to_utc_day(self) -> None:
        start, end = _anomaly_evaluation_window(AS_OF, 7)
        assert end == WINDOW_END
        assert start == WINDOW_START
        assert end - start == dt.timedelta(days=7)

    def test_window_same_for_any_time_within_day(self) -> None:
        morning = dt.datetime(2026, 12, 10, 1, 0, tzinfo=UTC)
        assert _anomaly_evaluation_window(morning, 7) == _anomaly_evaluation_window(AS_OF, 7)

    def test_window_rejects_non_positive_days(self) -> None:
        with pytest.raises(ValueError):
            _anomaly_evaluation_window(AS_OF, 0)

    def test_default_window_days(self) -> None:
        assert ANOMALY_EVALUATION_WINDOW_DAYS == 7

    def test_evaluation_id_is_deterministic(self) -> None:
        kwargs = {
            "rule_id": "PRICE_PCT_5M",
            "symbol": "BTCUSDT",
            "market_type": "USDM_FUTURES",
            "window_start": WINDOW_START,
            "window_end": WINDOW_END,
        }
        assert _anomaly_evaluation_id(**kwargs) == _anomaly_evaluation_id(**kwargs)

    def test_evaluation_id_differs_by_group_and_window(self) -> None:
        base = {
            "rule_id": "PRICE_PCT_5M",
            "symbol": "BTCUSDT",
            "market_type": "USDM_FUTURES",
            "window_start": WINDOW_START,
            "window_end": WINDOW_END,
        }
        base_id = _anomaly_evaluation_id(**base)
        assert _anomaly_evaluation_id(**{**base, "symbol": "ETHUSDT"}) != base_id
        assert _anomaly_evaluation_id(**{**base, "rule_id": "VOLUME_SPIKE"}) != base_id
        assert (
            _anomaly_evaluation_id(
                **{
                    **base,
                    "window_start": WINDOW_START - dt.timedelta(days=7),
                    "window_end": WINDOW_START,
                }
            )
            != base_id
        )


# ============================================================================
# 聚合与写入
# ============================================================================


class TestEvaluateAnomalyRules:
    def test_empty_events_writes_nothing(self, frozen_as_of) -> None:
        db = _FakeSession(rows=[[]])

        result = BatchEvaluationService.evaluate_anomaly_rules(db, as_of=AS_OF)

        assert result == {
            "window_start": WINDOW_START,
            "window_end": WINDOW_END,
            "groups": 0,
            "inserted": 0,
            "updated": 0,
        }
        assert db.added == []

    def test_groups_and_fields_aggregated_from_events(self, frozen_as_of) -> None:
        rows = [
            ("PRICE_PCT_5M", "BTCUSDT", "USDM_FUTURES", 5),
            ("VOLUME_SPIKE", "ETHUSDT", "USDM_FUTURES", 2),
        ]
        db = _FakeSession(rows=[rows])

        result = BatchEvaluationService.evaluate_anomaly_rules(db, as_of=AS_OF)

        assert result["groups"] == 2
        assert result["inserted"] == 2
        assert result["updated"] == 0

        written = {r.rule_id: r for r in db.added}
        btc = written["PRICE_PCT_5M"]
        assert btc.evaluation_id == _anomaly_evaluation_id(
            rule_id="PRICE_PCT_5M",
            symbol="BTCUSDT",
            market_type="USDM_FUTURES",
            window_start=WINDOW_START,
            window_end=WINDOW_END,
        )
        assert btc.symbol == "BTCUSDT"
        assert btc.market_type == "USDM_FUTURES"
        assert btc.window_start == WINDOW_START
        assert btc.window_end == WINDOW_END
        assert btc.triggered_count == 5
        assert btc.evaluator_version == EVALUATOR_VERSION
        assert btc.created_at == AS_OF

    def test_does_not_fabricate_accuracy_without_outcome_data(self, frozen_as_of) -> None:
        """没有事后真实方向数据时：不虚构 correct_count，准确率为空且标记样本不足。"""
        db = _FakeSession(rows=[[("PRICE_PCT_5M", "BTCUSDT", "USDM_FUTURES", 7)]])

        BatchEvaluationService.evaluate_anomaly_rules(db, as_of=AS_OF)

        (written,) = db.added
        assert written.correct_count == 0
        assert written.sample_size == 0
        assert written.skipped_count == 7  # 全部触发都没有可判断样本
        assert written.accuracy is None
        assert written.is_insufficient_sample is True
        assert written.confidence_level == "INSUFFICIENT"

    def test_query_filters_by_window_and_groups_by_rule_symbol_market(self, frozen_as_of) -> None:
        db = _FakeSession(rows=[[]])

        BatchEvaluationService.evaluate_anomaly_rules(db, as_of=AS_OF, window_days=3)

        (stmt,) = db.executed
        sql = str(stmt.compile(dialect=postgresql.dialect()))
        assert "anomaly_events.detected_at >= " in sql
        assert "anomaly_events.detected_at < " in sql
        assert (
            "GROUP BY anomaly_events.rule_id, anomaly_events.symbol, anomaly_events.market_type"
            in sql
        )
        params = stmt.compile(dialect=postgresql.dialect()).params
        assert WINDOW_END - dt.timedelta(days=3) in params.values()
        assert WINDOW_END in params.values()

    def test_idempotent_rerun_updates_same_rows(self, frozen_as_of) -> None:
        """同一窗口重复执行：第二次命中已有行并原地更新，不新增。"""
        rows = [("PRICE_PCT_5M", "BTCUSDT", "USDM_FUTURES", 4)]
        db = _FakeSession(rows=[rows, rows])

        first = BatchEvaluationService.evaluate_anomaly_rules(db, as_of=AS_OF)
        second = BatchEvaluationService.evaluate_anomaly_rules(db, as_of=AS_OF)

        assert (first["inserted"], first["updated"]) == (1, 0)
        assert (second["inserted"], second["updated"]) == (0, 1)
        # 表中仍只有一行
        assert len(db.existing) == 1
        assert len(db.added) == 1

    def test_rerun_refreshes_counts_and_version(self, frozen_as_of) -> None:
        existing = _existing(triggered_count=1, evaluator_version="v0.0.1")
        db = _FakeSession(
            rows=[[("PRICE_PCT_5M", "BTCUSDT", "USDM_FUTURES", 9)]],
            existing={existing.evaluation_id: existing},
        )

        BatchEvaluationService.evaluate_anomaly_rules(db, as_of=AS_OF)

        assert db.added == []
        assert existing.triggered_count == 9
        assert existing.skipped_count == 9
        assert existing.sample_size == 0
        assert existing.accuracy is None
        assert existing.evaluator_version == EVALUATOR_VERSION

    def test_database_error_propagates(self, frozen_as_of) -> None:
        db = _FakeSession(error=RuntimeError("boom"))

        with pytest.raises(RuntimeError, match="boom"):
            BatchEvaluationService.evaluate_anomaly_rules(db, as_of=AS_OF)

    def test_uses_injected_clock_when_as_of_omitted(self, frozen_as_of) -> None:
        db = _FakeSession(rows=[[]])

        result = BatchEvaluationService.evaluate_anomaly_rules(db)

        assert result["window_end"] == WINDOW_END
        assert result["window_start"] == WINDOW_START


# =============================================================================
# 与调度任务合并
# =============================================================================


class TestSchedulerMergesAnomalyStats:
    def test_execute_evaluation_batch_merges_anomaly_stats(self) -> None:
        from aicrypto.services import scheduler_daemon as mod

        batch_result = {"marked_expired": 1, "evaluated": 2, "failed": 0, "skipped": 0}
        anomaly_result = {
            "window_start": WINDOW_START,
            "window_end": WINDOW_END,
            "groups": 3,
            "inserted": 2,
            "updated": 1,
        }
        lock = MagicMock(acquired=True)
        scope = MagicMock()
        scope.__enter__.return_value = MagicMock(spec=[])
        scope.__exit__.return_value = False

        with (
            patch.object(mod, "get_settings", return_value=MagicMock()),
            patch.object(mod, "session_scope", return_value=scope),
            patch("aicrypto.services.scheduler_lock.DistributedLock") as lock_class,
            patch(
                "aicrypto.services.batch_evaluation.BatchEvaluationService.evaluate_batch",
                return_value=batch_result,
            ) as evaluate_batch,
            patch(
                "aicrypto.services.batch_evaluation.BatchEvaluationService.evaluate_anomaly_rules",
                return_value=anomaly_result,
            ) as evaluate_anomaly,
        ):
            lock_class.return_value.__enter__.return_value = lock

            mod._execute_evaluation_batch()

        evaluate_batch.assert_called_once()
        evaluate_anomaly.assert_called_once()
        # 两个统计在同一会话内执行
        db = scope.__enter__.return_value
        assert evaluate_batch.call_args.args[0] is db
        assert evaluate_anomaly.call_args.args[0] is db

    def test_execute_evaluation_batch_logs_db_error_with_traceback(self, caplog) -> None:
        from aicrypto.services import scheduler_daemon as mod

        lock = MagicMock(acquired=True)
        scope = MagicMock()
        scope.__enter__.return_value = MagicMock(spec=[])
        scope.__exit__.return_value = False

        with (
            patch.object(mod, "get_settings", return_value=MagicMock()),
            patch.object(mod, "session_scope", return_value=scope),
            patch("aicrypto.services.scheduler_lock.DistributedLock") as lock_class,
            patch(
                "aicrypto.services.batch_evaluation.BatchEvaluationService.evaluate_batch",
                side_effect=RuntimeError("db down"),
            ),
            caplog.at_level("ERROR"),
        ):
            lock_class.return_value.__enter__.return_value = lock

            mod._execute_evaluation_batch()  # 调度任务不抛出

        records = [r for r in caplog.records if "批量评估失败" in r.message]
        assert records
        assert records[0].exc_info is not None  # 数据库异常带堆栈记录，未被静默吞掉
