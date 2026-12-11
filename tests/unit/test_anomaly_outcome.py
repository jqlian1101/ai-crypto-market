"""异动后方向判定口径单元测试（``domain/evaluation/anomaly_outcome.py``）。

覆盖：

- horizon 解析与评估周期选择（1h/4h 各自独立）；
- 方向主张映射（NEUTRAL / NULL 不进入准确率）；
- 未到期不评估、无基准/终点、数据缺口、陈旧端点一律跳过；
- **无未来泄漏**：窗口终点之后的 K 线不改变判定；
- FLAT 计为未命中但保留实际标签；
- 重叠窗口去重（PRD 33.7.1 的 50% 口径）。
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest

from aicrypto.domain.evaluation.anomaly_outcome import (
    AnomalyOutcomeStatus,
    OutcomeCandle,
    anomaly_predicted_direction,
    dedupe_overlapping_windows,
    evaluate_anomaly_outcome,
    evaluation_timeframe,
    horizon_end,
    horizon_seconds,
    parse_horizons,
)
from aicrypto.domain.evaluation.metrics import DirectionLabel, PredictedDirection

UTC = dt.UTC
DETECTED = dt.datetime(2026, 12, 5, 12, 3, tzinfo=UTC)
STEP = dt.timedelta(minutes=5)


def _candles(
    *,
    start: dt.datetime,
    count: int,
    first_close: Decimal = Decimal("100"),
    step_pct: Decimal = Decimal("0.1"),
) -> list[OutcomeCandle]:
    """从 ``start`` 起连续 ``count`` 根 5m K 线，收盘价等差变化。"""
    candles = []
    price = first_close
    close_time = start + STEP
    for _ in range(count):
        candles.append(
            OutcomeCandle(open_time=close_time - STEP, close_time=close_time, close=price)
        )
        price += step_pct
        close_time += STEP
    return candles


#: 覆盖 DETECTED 前 30m 到后 5h 的连续 K 线。
FULL = _candles(start=DETECTED - dt.timedelta(minutes=30), count=66)


class TestHorizonParsing:
    def test_units(self) -> None:
        assert horizon_seconds("1h") == 3600
        assert horizon_seconds("4h") == 14400
        assert horizon_seconds("30m") == 1800
        assert horizon_seconds("1d") == 86400

    @pytest.mark.parametrize("bad", ["", "1x", "0h", "-1h", "h", "1.5h"])
    def test_invalid(self, bad: str) -> None:
        with pytest.raises(ValueError):
            horizon_seconds(bad)

    def test_parse_horizons_keeps_order_and_dedupes(self) -> None:
        assert parse_horizons("4h, 1h ,1h") == ("4h", "1h")

    def test_parse_horizons_rejects_empty(self) -> None:
        with pytest.raises(ValueError):
            parse_horizons(" , ")

    def test_horizon_end(self) -> None:
        assert horizon_end(DETECTED, "1h") == DETECTED + dt.timedelta(hours=1)

    @pytest.mark.parametrize(
        ("horizon", "expected"),
        [("30m", "5m"), ("1h", "5m"), ("4h", "5m"), ("90m", "5m"), ("1d", "5m")],
    )
    def test_evaluation_timeframe_picks_finest_divisor(self, horizon: str, expected: str) -> None:
        assert evaluation_timeframe(horizon) == expected


class TestPredictedDirection:
    def test_mapping(self) -> None:
        assert anomaly_predicted_direction("UP") == PredictedDirection.LONG
        assert anomaly_predicted_direction("DOWN") == PredictedDirection.SHORT

    @pytest.mark.parametrize("value", ["NEUTRAL", None, ""])
    def test_no_direction_claim(self, value: str | None) -> None:
        assert anomaly_predicted_direction(value) is None


class TestEvaluateOutcome:
    def test_up_and_price_rose_is_correct(self) -> None:
        outcome = evaluate_anomaly_outcome(
            direction="UP",
            detected_at=DETECTED,
            horizon="1h",
            candles=FULL,
            as_of=DETECTED + dt.timedelta(hours=2),
        )
        assert outcome.status is AnomalyOutcomeStatus.EVALUATED
        assert outcome.is_correct is True
        assert outcome.actual_label is DirectionLabel.UP
        assert outcome.return_pct is not None and outcome.return_pct > 0

    def test_up_and_price_fell_is_incorrect(self) -> None:
        falling = _candles(
            start=DETECTED - dt.timedelta(minutes=30),
            count=66,
            first_close=Decimal("100"),
            step_pct=Decimal("-0.1"),
        )
        outcome = evaluate_anomaly_outcome(
            direction="UP",
            detected_at=DETECTED,
            horizon="1h",
            candles=falling,
            as_of=DETECTED + dt.timedelta(hours=2),
        )
        assert outcome.status is AnomalyOutcomeStatus.EVALUATED
        assert outcome.is_correct is False
        assert outcome.actual_label is DirectionLabel.DOWN

    def test_flat_is_counted_but_not_correct_and_label_kept(self) -> None:
        flat = [
            OutcomeCandle(open_time=c.open_time, close_time=c.close_time, close=Decimal("100"))
            for c in FULL
        ]
        outcome = evaluate_anomaly_outcome(
            direction="UP",
            detected_at=DETECTED,
            horizon="1h",
            candles=flat,
            as_of=DETECTED + dt.timedelta(hours=2),
        )
        assert outcome.status is AnomalyOutcomeStatus.EVALUATED
        assert outcome.is_correct is False
        assert outcome.actual_label is DirectionLabel.FLAT
        assert outcome.return_pct == 0

    def test_not_matured_does_not_evaluate(self) -> None:
        """未到期：即使已经有（未来的）K 线也不评估。"""
        outcome = evaluate_anomaly_outcome(
            direction="UP",
            detected_at=DETECTED,
            horizon="4h",
            candles=FULL,
            as_of=DETECTED + dt.timedelta(hours=1),
        )
        assert outcome.status is AnomalyOutcomeStatus.SKIPPED_NOT_MATURED
        assert outcome.is_counted is False

    def test_neutral_direction_skipped(self) -> None:
        outcome = evaluate_anomaly_outcome(
            direction="NEUTRAL",
            detected_at=DETECTED,
            horizon="1h",
            candles=FULL,
            as_of=DETECTED + dt.timedelta(hours=2),
        )
        assert outcome.status is AnomalyOutcomeStatus.SKIPPED_NO_DIRECTION

    def test_no_baseline_skipped(self) -> None:
        only_future = [c for c in FULL if c.close_time > DETECTED]
        outcome = evaluate_anomaly_outcome(
            direction="UP",
            detected_at=DETECTED,
            horizon="1h",
            candles=only_future,
            as_of=DETECTED + dt.timedelta(hours=2),
        )
        assert outcome.status is AnomalyOutcomeStatus.SKIPPED_NO_BASELINE

    def test_stale_baseline_is_data_gap(self) -> None:
        # 异动前 1h 内全部缺根：最后一根基准价 K 线比 detected_at 早 1 小时。
        long_series = _candles(
            start=DETECTED - dt.timedelta(minutes=90),
            count=36 + 60,
        )
        gapped = [
            c
            for c in long_series
            if not (DETECTED - dt.timedelta(hours=1) < c.close_time <= DETECTED)
        ]
        assert max(c.close_time for c in gapped if c.close_time <= DETECTED) == (
            DETECTED - dt.timedelta(hours=1)
        )
        outcome = evaluate_anomaly_outcome(
            direction="UP",
            detected_at=DETECTED,
            horizon="1h",
            candles=gapped,
            as_of=DETECTED + dt.timedelta(hours=2),
        )
        assert outcome.status is AnomalyOutcomeStatus.SKIPPED_DATA_GAP

    def test_no_endpoint_skipped(self) -> None:
        up_to_detected = [c for c in FULL if c.close_time <= DETECTED]
        outcome = evaluate_anomaly_outcome(
            direction="UP",
            detected_at=DETECTED,
            horizon="1h",
            candles=up_to_detected,
            as_of=DETECTED + dt.timedelta(hours=2),
        )
        assert outcome.status is AnomalyOutcomeStatus.SKIPPED_NO_ENDPOINT

    def test_gap_inside_window_skipped(self) -> None:
        # 丢窗口中段的一根 K 线（索引 10 = DETECTED + 25m，落在 1h 窗口内）。
        missing = FULL[10]
        assert DETECTED < missing.close_time <= DETECTED + dt.timedelta(hours=1)
        holed = [c for c in FULL if c != missing]
        outcome = evaluate_anomaly_outcome(
            direction="UP",
            detected_at=DETECTED,
            horizon="1h",
            candles=holed,
            as_of=DETECTED + dt.timedelta(hours=2),
        )
        assert outcome.status is AnomalyOutcomeStatus.SKIPPED_DATA_GAP

    def test_stale_endpoint_skipped(self) -> None:
        # 窗口末尾两根缺失：终点比 horizon_end 早超过一根。
        truncated = [c for c in FULL if c.close_time <= DETECTED + dt.timedelta(minutes=50)]
        outcome = evaluate_anomaly_outcome(
            direction="UP",
            detected_at=DETECTED,
            horizon="1h",
            candles=truncated,
            as_of=DETECTED + dt.timedelta(hours=2),
        )
        assert outcome.status is AnomalyOutcomeStatus.SKIPPED_DATA_GAP

    def test_no_future_leakage(self) -> None:
        """窗口终点之后的大跌不改变 1h 判定。"""
        crash = [
            OutcomeCandle(
                open_time=c.open_time,
                close_time=c.close_time,
                close=Decimal("1") if c.close_time > DETECTED + dt.timedelta(hours=1) else c.close,
            )
            for c in FULL
        ]
        base = evaluate_anomaly_outcome(
            direction="UP",
            detected_at=DETECTED,
            horizon="1h",
            candles=FULL,
            as_of=DETECTED + dt.timedelta(hours=2),
        )
        leaked = evaluate_anomaly_outcome(
            direction="UP",
            detected_at=DETECTED,
            horizon="1h",
            candles=crash,
            as_of=DETECTED + dt.timedelta(hours=2),
        )
        assert leaked == base
        assert leaked.is_correct is True


class TestDedupeOverlappingWindows:
    def test_keeps_earliest_of_overlapping(self) -> None:
        windows = [
            (DETECTED, DETECTED + dt.timedelta(hours=1)),
            (DETECTED + dt.timedelta(minutes=30), DETECTED + dt.timedelta(minutes=90)),
        ]
        assert dedupe_overlapping_windows(windows) == [0]

    def test_half_overlap_counts_as_overlap(self) -> None:
        """恰好 50% 交集按 PRD 33.7.1 的更保守口径判为重叠。"""
        windows = [
            (DETECTED, DETECTED + dt.timedelta(hours=1)),
            (DETECTED + dt.timedelta(minutes=30), DETECTED + dt.timedelta(minutes=90)),
        ]
        assert dedupe_overlapping_windows(windows, overlap_threshold=0.5) == [0]

    def test_disjoint_windows_all_kept(self) -> None:
        windows = [
            (DETECTED, DETECTED + dt.timedelta(hours=1)),
            (DETECTED + dt.timedelta(hours=1), DETECTED + dt.timedelta(hours=2)),
        ]
        assert dedupe_overlapping_windows(windows) == [0, 1]
