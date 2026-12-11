"""anomaly_evaluations 生产写入闭环单元测试。

覆盖 ``BatchEvaluationService.evaluate_anomaly_rules``：

- 聚合字段：按 (rule_id, rule_version, symbol, market_type, horizon) 分组；
- horizon 隔离：1h / 4h 各自成行，样本与正确数绝不混合汇总；
- 真实方向判定：已收盘 K 线判对/判错/横盘，未到期与数据缺口跳过；
- 不虚构准确率：样本不足时 accuracy=None、confidence_level=INSUFFICIENT；
- fingerprint revisions 去重：同一事件的首投 + AI 解读行只算一次触发；
- 重叠窗口去重：同组重叠样本只算一次；
- 幂等：同一窗口重复执行 upsert 同一 evaluation_id，不新增行；
- 窗口过滤与数据库异常向上抛出。

数据库用最小 Fake Session（``scalars`` / ``execute`` / ``get`` / ``add``），
不连真实数据库。
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest
from sqlalchemy.dialects import postgresql

from aicrypto.common.clock import FrozenClock, reset_clock, set_clock
from aicrypto.domain.evaluation.evaluation_spec import EVALUATOR_VERSION
from aicrypto.infrastructure.database.models.anomaly import AnomalyEvent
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
DETECTED = dt.datetime(2026, 12, 5, 12, 3, tzinfo=UTC)
STEP = dt.timedelta(minutes=5)


# ============================================================================
# Fake Session / 行对象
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
    """按调用顺序返回预置结果。

    ``scalars`` 依次弹出 ``scalar_results`` 中的列表（事件查询），
    ``execute`` 依次弹出 ``rows`` 中的列表（K 线查询），``get`` 查已有行。
    艉 ``error`` 非空时第一次调用即抛出。
    """

    def __init__(
        self,
        rows: list[list] | None = None,
        *,
        scalar_results: list[list] | None = None,
        existing: dict[str, AnomalyEvaluation] | None = None,
        error: Exception | None = None,
    ) -> None:
        self._rows = list(rows or [])
        self._scalars = list(scalar_results or [])
        self.existing = dict(existing or {})
        self._error = error
        self.executed: list = []
        self.added: list = []

    def _check(self):
        if self._error is not None:
            raise self._error

    def execute(self, stmt):
        self._check()
        self.executed.append(stmt)
        return _FakeResult(self._rows.pop(0) if self._rows else [])

    def scalars(self, stmt):
        self._check()
        self.executed.append(stmt)
        return _FakeResult(self._scalars.pop(0) if self._scalars else [])

    def get(self, _model, key):
        return self.existing.get(key)

    def add(self, obj) -> None:
        self.added.append(obj)
        if isinstance(obj, AnomalyEvaluation):
            self.existing[obj.evaluation_id] = obj


def _event(
    *,
    rule_id: str = "PRICE_PCT_5M",
    rule_version: str = "v1",
    symbol: str = "BTCUSDT",
    market_type: str = "USDM_FUTURES",
    direction: str | None = "UP",
    detected_at: dt.datetime = DETECTED,
    fingerprint: str | None = None,
    revision: int = 0,
) -> AnomalyEvent:
    fp = fingerprint or f"ae_{rule_id}_{detected_at:%Y%m%d%H%M%S}"
    return AnomalyEvent(
        anomaly_event_id=f"{fp}_r{revision}",
        detected_at=detected_at,
        symbol=symbol,
        market_type=market_type,
        rule_id=rule_id,
        rule_version=rule_version,
        severity="WARN",
        window_start=detected_at - STEP,
        window_end=detected_at,
        metrics={},
        threshold={},
        direction=direction,
        cooldown_key=f"{symbol}:{rule_id}",
        fingerprint=fp,
        revision=revision,
        revision_reason="INITIAL_DETERMINISTIC",
        notification_status="PENDING",
    )


def _candles(
    *,
    start: dt.datetime,
    count: int,
    first_close: Decimal = Decimal("100"),
    step_pct: Decimal = Decimal("0.1"),
) -> list[tuple[dt.datetime, Decimal]]:
    """连续 5m K 线 ``(close_time, close)``。"""
    rows = []
    price = first_close
    close_time = start + STEP
    for _ in range(count):
        rows.append((close_time, price))
        price += step_pct
        close_time += STEP
    return rows


#: 覆盖 DETECTED 前后 5h+ 的完整 K 线（升序）。
FULL_CANDLES = _candles(start=DETECTED - dt.timedelta(minutes=30), count=66)
FALLING_CANDLES = _candles(
    start=DETECTED - dt.timedelta(minutes=30), count=66, step_pct=Decimal("-0.1")
)


def _existing(**overrides) -> AnomalyEvaluation:
    values = {
        "evaluation_id": _anomaly_evaluation_id(
            rule_id="PRICE_PCT_5M",
            rule_version="v1",
            symbol="BTCUSDT",
            market_type="USDM_FUTURES",
            horizon="1h",
            window_start=WINDOW_START,
            window_end=WINDOW_END,
        ),
        "rule_id": "PRICE_PCT_5M",
        "rule_version": "v1",
        "symbol": "BTCUSDT",
        "market_type": "USDM_FUTURES",
        "horizon": "1h",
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

    def test_window_rejects_non_positive_days(self) -> None:
        with pytest.raises(ValueError):
            _anomaly_evaluation_window(AS_OF, 0)

    def test_default_window_days(self) -> None:
        assert ANOMALY_EVALUATION_WINDOW_DAYS == 7

    def test_evaluation_id_separates_horizon_and_rule_version(self) -> None:
        base = {
            "rule_id": "PRICE_PCT_5M",
            "rule_version": "v1",
            "symbol": "BTCUSDT",
            "market_type": "USDM_FUTURES",
            "horizon": "1h",
            "window_start": WINDOW_START,
            "window_end": WINDOW_END,
        }
        base_id = _anomaly_evaluation_id(**base)
        assert _anomaly_evaluation_id(**{**base, "horizon": "4h"}) != base_id
        assert _anomaly_evaluation_id(**{**base, "rule_version": "v2"}) != base_id
        assert _anomaly_evaluation_id(**base) == base_id


# ============================================================================
# 聚合与写入
# ============================================================================


class TestEvaluateAnomalyRules:
    def _run(self, db, **kwargs):
        kwargs.setdefault("as_of", AS_OF)
        return BatchEvaluationService.evaluate_anomaly_rules(db, horizons=("1h",), **kwargs)

    def test_empty_events_writes_nothing(self, frozen_as_of) -> None:
        db = _FakeSession(scalar_results=[[]])

        result = self._run(db)

        assert result == {
            "window_start": WINDOW_START,
            "window_end": WINDOW_END,
            "horizons": ["1h"],
            "groups": 0,
            "inserted": 0,
            "updated": 0,
        }
        assert db.added == []

    def test_real_outcome_counted_from_closed_candles(self, frozen_as_of) -> None:
        """UP 异动后价格上涨：进入样本且判对。"""
        db = _FakeSession(rows=[FULL_CANDLES], scalar_results=[[_event()]])

        result = self._run(db)

        assert result["groups"] == 1
        (written,) = db.added
        assert written.horizon == "1h"
        assert written.triggered_count == 1
        assert written.sample_size == 1
        assert written.correct_count == 1
        assert written.skipped_count == 0
        # 1 个样本 < 方向准确率门槛 50：不写准确率，但计数照实保留。
        assert written.accuracy is None
        assert written.is_insufficient_sample is True
        assert written.confidence_level == "INSUFFICIENT"
        assert written.evaluator_version == EVALUATOR_VERSION

    def test_accuracy_written_only_when_sample_sufficient(self, frozen_as_of) -> None:
        """样本 ≥ 50（方向准确率 N_min）时才写 accuracy。"""
        events = [
            _event(
                detected_at=WINDOW_START + dt.timedelta(hours=1 + 2 * i),
                fingerprint=f"ae_{i}",
            )
            for i in range(60)
        ]
        week_candles = _candles(start=WINDOW_START, count=2016)
        db = _FakeSession(rows=[week_candles], scalar_results=[events])

        self._run(db)

        (written,) = db.added
        assert written.sample_size == 60
        assert written.correct_count == 60
        assert written.is_insufficient_sample is False
        # 60 在 [N_min=50, 2×N_min=100) 之间：有值但低置信（PRD 33.6.2）。
        assert written.confidence_level == "LOW_CONFIDENCE"
        assert written.accuracy == Decimal(1)

    def test_incorrect_direction_counted_as_miss(self, frozen_as_of) -> None:
        db = _FakeSession(rows=[FALLING_CANDLES], scalar_results=[[_event(direction="UP")]])

        self._run(db)

        (written,) = db.added
        assert written.sample_size == 1
        assert written.correct_count == 0
        assert written.accuracy is None  # 样本不足不写值
        assert written.skipped_count == 0

    def test_neutral_direction_is_skipped_not_counted(self, frozen_as_of) -> None:
        """NEUTRAL 没有方向主张：不进样本，也不当成横盘命中。"""
        db = _FakeSession(rows=[FULL_CANDLES], scalar_results=[[_event(direction="NEUTRAL")]])

        self._run(db)

        (written,) = db.added
        assert written.triggered_count == 1
        assert written.sample_size == 0
        assert written.correct_count == 0
        assert written.accuracy is None
        assert written.is_insufficient_sample is True

    def test_not_matured_event_is_skipped(self, frozen_as_of) -> None:
        """事件在窗口末尾、4h 尚未到期：不计入样本。"""
        late = _event(detected_at=WINDOW_END - dt.timedelta(minutes=30))
        db = _FakeSession(rows=[FULL_CANDLES], scalar_results=[[late]])

        BatchEvaluationService.evaluate_anomaly_rules(db, as_of=AS_OF, horizons=("4h",))

        (written,) = db.added
        assert written.sample_size == 0
        assert written.skipped_count == 1

    def test_data_gap_event_is_skipped(self, frozen_as_of) -> None:
        """K 线有缺口：不用残缺数据算收益，记入 skipped。"""
        holed = [c for i, c in enumerate(FULL_CANDLES) if i != 10]
        db = _FakeSession(rows=[holed], scalar_results=[[_event()]])

        self._run(db)

        (written,) = db.added
        assert written.sample_size == 0
        assert written.skipped_count == 1

    def test_fingerprint_revisions_counted_once(self, frozen_as_of) -> None:
        """同一事件的首投 + AI 解读行只算一次触发，不重复计数。"""
        first = _event(fingerprint="ae_same", revision=0)
        ai = _event(fingerprint="ae_same", revision=1)
        db = _FakeSession(rows=[FULL_CANDLES], scalar_results=[[first, ai]])

        self._run(db)

        (written,) = db.added
        assert written.triggered_count == 1
        assert written.sample_size == 1

    def test_overlapping_windows_deduped(self, frozen_as_of) -> None:
        """同组两条重叠事件（相隔 10m < 1h）只保留一条样本。"""
        a = _event(detected_at=DETECTED, fingerprint="ae_a")
        b = _event(detected_at=DETECTED + dt.timedelta(minutes=10), fingerprint="ae_b")
        db = _FakeSession(rows=[FULL_CANDLES], scalar_results=[[a, b]])

        self._run(db)

        (written,) = db.added
        assert written.triggered_count == 2
        assert written.sample_size == 1
        assert written.skipped_count == 1

    def test_horizons_are_separate_rows(self, frozen_as_of) -> None:
        """1h 与 4h 各自成行，样本绝不合并。"""
        db = _FakeSession(
            rows=[FULL_CANDLES, FULL_CANDLES],
            scalar_results=[[_event()]],
        )

        result = BatchEvaluationService.evaluate_anomaly_rules(
            db, as_of=AS_OF, horizons=("1h", "4h")
        )

        assert result["groups"] == 2
        by_horizon = {row.horizon: row for row in db.added}
        assert set(by_horizon) == {"1h", "4h"}
        assert by_horizon["1h"].evaluation_id != by_horizon["4h"].evaluation_id

    def test_rule_versions_are_separate_rows(self, frozen_as_of) -> None:
        db = _FakeSession(
            rows=[FULL_CANDLES],
            scalar_results=[
                [_event(rule_version="v1"), _event(rule_version="v2", fingerprint="b")]
            ],
        )

        self._run(db)

        written = {row.rule_version: row for row in db.added}
        assert set(written) == {"v1", "v2"}

    def test_candle_query_has_no_future_rows(self, frozen_as_of) -> None:
        """K 线查询只读已收盘且不晚于评估截止的行情。"""
        db = _FakeSession(rows=[[]], scalar_results=[[_event()]])

        self._run(db)

        sql = str(db.executed[-1].compile(dialect=postgresql.dialect()))
        assert "market_candles.is_closed" in sql
        assert "market_candles.close_time <=" in sql

    def test_idempotent_rerun_updates_same_rows(self, frozen_as_of) -> None:
        db = _FakeSession(
            rows=[FULL_CANDLES, FULL_CANDLES],
            scalar_results=[[_event()], [_event()]],
        )

        first = self._run(db)
        second = self._run(db)

        assert (first["inserted"], first["updated"]) == (1, 0)
        assert (second["inserted"], second["updated"]) == (0, 1)
        assert len(db.existing) == 1
        assert len(db.added) == 1

    def test_rerun_refreshes_counts_and_version(self, frozen_as_of) -> None:
        existing = _existing(triggered_count=1, evaluator_version="v0.0.1")
        db = _FakeSession(
            rows=[FULL_CANDLES],
            scalar_results=[[_event()]],
            existing={existing.evaluation_id: existing},
        )

        self._run(db)

        assert db.added == []
        assert existing.triggered_count == 1
        assert existing.sample_size == 1
        assert existing.correct_count == 1
        assert existing.horizon == "1h"
        assert existing.evaluator_version == EVALUATOR_VERSION

    def test_database_error_propagates(self, frozen_as_of) -> None:
        db = _FakeSession(error=RuntimeError("boom"))

        with pytest.raises(RuntimeError, match="boom"):
            self._run(db)

    def test_uses_injected_clock_when_as_of_omitted(self, frozen_as_of) -> None:
        db = _FakeSession(scalar_results=[[]])

        result = BatchEvaluationService.evaluate_anomaly_rules(db, horizons=("1h",))

        assert result["window_end"] == WINDOW_END
        assert result["window_start"] == WINDOW_START


# =============================================================================
# 与调度任务合并
# =============================================================================


class TestSchedulerMergesAnomalyStats:
    def test_execute_evaluation_batch_merges_anomaly_stats(self) -> None:
        from unittest.mock import MagicMock, patch

        from aicrypto.services import scheduler_daemon as mod

        batch_result = {"marked_expired": 1, "evaluated": 2, "failed": 0, "skipped": 0}
        anomaly_result = {
            "window_start": WINDOW_START,
            "window_end": WINDOW_END,
            "horizons": ["1h", "4h"],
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
            ),
            patch(
                "aicrypto.services.batch_evaluation.BatchEvaluationService.evaluate_anomaly_rules",
                return_value=anomaly_result,
            ) as evaluate_anomaly,
        ):
            lock_class.return_value.__enter__.return_value = lock

            mod._execute_evaluation_batch()

        evaluate_anomaly.assert_called_once()
        # 两个统计在同一会话内执行
        db = scope.__enter__.return_value
        assert evaluate_anomaly.call_args.args[0] is db
