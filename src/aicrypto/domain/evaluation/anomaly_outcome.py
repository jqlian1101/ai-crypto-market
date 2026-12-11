"""异动后方向判定口径（PRD 22.6 / 30.9.3 / 第 33 章）。

本模块是「异动规则有效率」的**唯一口径实现**，服务层只负责取数与聚合。
口径要点（每条都是刻意的选择，不是默认值）：

- **horizon 独立**：``ANOMALY_EVAL_HORIZONS`` 的每个窗口各自成组、各自评估。
  1h 与 4h 的窗口长度不同，方向命中不可比（PRD 33.5.3 对 MFE/MAE 的
  「跨窗口不可比」同理），绝不把两者加进同一个准确率。
- **基准价 ``C(t0)``**：异动 ``detected_at`` 时刻**已收盘** K 线的最后收盘价。
  事件表里没有冻结成交价（扫描链路的 ``market_snapshot_id`` 为 ``None``），
  因此只能用可复现的行情基准；该基准只读 ``close_time <= detected_at`` 的
  K 线，不含未来数据。
- **终点价**：``close_time <= detected_at + horizon`` 的最后一根已收盘 K 线
  收盘价。窗口终点之后的数据一律不读（无未来函数）。
- **未到期不评估**：``as_of < detected_at + horizon`` 时为
  ``SKIPPED_NOT_MATURED``，不计入样本。
- **数据缺口跳过**：基准价或终点价陈旧超过一根 K 线、窗口内 K 线不连续时
  为 ``SKIPPED_DATA_GAP`` / ``SKIPPED_NO_ENDPOINT``，不用残缺数据算收益。
- **NEUTRAL / NULL 方向不进入准确率**：规则没有方向主张就没有「命中」可言，
  记 ``SKIPPED_NO_DIRECTION``。不把 NEUTRAL 当成 FLAT 命中来抬高准确率。
- **FLAT 计为未命中**：规则主张 UP/DOWN，市场最终在阈值内横盘，视为未确认
  （与 ``services/evaluation_engine.assess_direction`` 对 LONG/SHORT 的判定
  一致）。实际标签保留在返回值中，便于将来按 PRD 33.3.2 的二分类口径重算。
- **重叠窗口去重**：同一分组内 ``[detected_at, detected_at + horizon]`` 重叠
  ≥50% 的样本高度相关（共同市场冲击），按 PRD 33.7.1 只保留最早者。
  这里不套用 33.7.1 的「每组最多 3 条」上限——那是预测报表的展示规则，
  不是相关性判据。
"""

from __future__ import annotations

import datetime as dt
import itertools
import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from aicrypto.domain.evaluation.evaluation_spec import (
    DIRECTION_THRESHOLD_PCT,
    OVERLAP_RATIO_THRESHOLD,
)
from aicrypto.domain.evaluation.metrics import (
    DirectionLabel,
    PredictedDirection,
    direction_label,
    window_overlap_ratio,
)
from aicrypto.domain.market.quality import TIMEFRAME_SECONDS

__all__ = [
    "AnomalyOutcome",
    "AnomalyOutcomeStatus",
    "OutcomeCandle",
    "anomaly_predicted_direction",
    "dedupe_overlapping_windows",
    "evaluate_anomaly_outcome",
    "evaluation_timeframe",
    "horizon_delta",
    "horizon_end",
    "horizon_seconds",
    "parse_horizons",
]

_UNIT_SECONDS = {"m": 60, "h": 3600, "d": 86400}
_HORIZON_RE = re.compile(r"^\s*(\d+)\s*(m|h|d)\s*$", re.IGNORECASE)

#: 端点取价可用的 K 线周期（按「越细越优先」排列）。
#:
#: 取能整除 horizon 的最细周期：周期越细，终点越贴近 ``horizon_end``，
#: 1h 与 4h 的收益区间才不会因为粗粒度 K 线被系统性地截短。
#: 1m 默认不采集（``MARKET_ENABLED_INTERVALS_1M=false``），故排在最后
#: 兜底：只有不能被其它周期整除的 horizon 才会用到它。
_EVAL_TIMEFRAMES = ("5m", "15m", "1h", "4h", "1m")


# ============================================================================
# horizon 解析
# ============================================================================


def horizon_seconds(horizon: str) -> int:
    """``'1h'`` / ``'30m'`` / ``'4h'`` / ``'1d'`` -> 秒数。无法解析时抛 ``ValueError``。"""
    match = _HORIZON_RE.match(horizon or "")
    if match is None:
        raise ValueError(f"无法解析 horizon: {horizon!r}（应为 '30m' / '1h' / '1d' 形式）")
    amount = int(match.group(1))
    if amount <= 0:
        raise ValueError(f"horizon 必须为正: {horizon!r}")
    return amount * _UNIT_SECONDS[match.group(2).lower()]


def horizon_delta(horizon: str) -> dt.timedelta:
    """horizon 对应的时长。"""
    return dt.timedelta(seconds=horizon_seconds(horizon))


def horizon_end(detected_at: dt.datetime, horizon: str) -> dt.datetime:
    """异动后评估窗口终点 ``detected_at + horizon``。"""
    return detected_at + horizon_delta(horizon)


def parse_horizons(raw: str) -> tuple[str, ...]:
    """解析 ``ANOMALY_EVAL_HORIZONS``（逗号分隔），保持顺序并去重。

    空串、未知单位一律抛 ``ValueError``：配置错误必须阻止运行，
    而不是静默退化成「没有 horizon」。
    """
    parts = [part.strip().lower() for part in (raw or "").split(",") if part.strip()]
    if not parts:
        raise ValueError("ANOMALY_EVAL_HORIZONS 不能为空")
    ordered: list[str] = []
    for part in parts:
        horizon_seconds(part)  # 校验
        if part not in ordered:
            ordered.append(part)
    return tuple(ordered)


def evaluation_timeframe(horizon: str) -> str:
    """评估用的 K 线周期：能整除 horizon 的最细周期（见 ``_EVAL_TIMEFRAMES``）。"""
    seconds = horizon_seconds(horizon)
    for timeframe in _EVAL_TIMEFRAMES:
        if seconds % TIMEFRAME_SECONDS[timeframe] == 0:
            return timeframe
    # 所有 horizon 都是整分钟，1m 必然整除，理论上不可达。
    raise ValueError(f"horizon 不是整分钟: {horizon!r}")


# ============================================================================
# 方向主张
# ============================================================================


_ANOMALY_TO_PREDICTED: dict[str, PredictedDirection] = {
    "UP": PredictedDirection.LONG,
    "DOWN": PredictedDirection.SHORT,
}


def anomaly_predicted_direction(direction: str | None) -> PredictedDirection | None:
    """异动 ``direction``（UP/DOWN/NEUTRAL/NULL）-> 方向主张。

    ``NEUTRAL`` 与 ``NULL`` 都返回 ``None``：没有方向主张，不进入准确率。
    """
    if direction is None:
        return None
    return _ANOMALY_TO_PREDICTED.get(direction.strip().upper())


# ============================================================================
# 事后表现判定
# ============================================================================


class AnomalyOutcomeStatus(StrEnum):
    """单条异动在某个 horizon 上的判定状态。"""

    EVALUATED = "EVALUATED"
    SKIPPED_NOT_MATURED = "SKIPPED_NOT_MATURED"
    SKIPPED_NO_DIRECTION = "SKIPPED_NO_DIRECTION"
    SKIPPED_NO_BASELINE = "SKIPPED_NO_BASELINE"
    SKIPPED_NO_ENDPOINT = "SKIPPED_NO_ENDPOINT"
    SKIPPED_DATA_GAP = "SKIPPED_DATA_GAP"


@dataclass(frozen=True, slots=True)
class OutcomeCandle:
    """判定只需要收盘价的已收盘 K 线。"""

    open_time: dt.datetime
    close_time: dt.datetime
    close: Decimal


@dataclass(frozen=True, slots=True)
class AnomalyOutcome:
    """一条异动在某个 horizon 上的事后表现。"""

    status: AnomalyOutcomeStatus
    return_pct: Decimal | None = None
    actual_label: DirectionLabel | None = None
    is_correct: bool | None = None
    baseline_close_time: dt.datetime | None = None
    endpoint_close_time: dt.datetime | None = None

    @property
    def is_counted(self) -> bool:
        """是否进入准确率样本（只有 ``EVALUATED`` 计数）。"""
        return self.status is AnomalyOutcomeStatus.EVALUATED


def evaluate_anomaly_outcome(
    *,
    direction: str | None,
    detected_at: dt.datetime,
    horizon: str,
    candles: Sequence[OutcomeCandle],
    as_of: dt.datetime,
    threshold_pct: Decimal = DIRECTION_THRESHOLD_PCT,
) -> AnomalyOutcome:
    """用已收盘 K 线判定异动后 ``horizon`` 内的方向是否被市场确认。

    ``candles`` 应覆盖 ``detected_at`` 前后足够范围（服务层一次取整段窗口），
    本函数自行选出基准价与终点价，并对连续性/陈旧度做校验。
    """
    predicted = anomaly_predicted_direction(direction)
    if predicted is None:
        return AnomalyOutcome(status=AnomalyOutcomeStatus.SKIPPED_NO_DIRECTION)

    window_end = horizon_end(detected_at, horizon)
    if as_of < window_end:
        return AnomalyOutcome(status=AnomalyOutcomeStatus.SKIPPED_NOT_MATURED)

    ordered = sorted(candles, key=lambda candle: candle.close_time)
    step = dt.timedelta(seconds=TIMEFRAME_SECONDS[evaluation_timeframe(horizon)])

    baseline_candles = [candle for candle in ordered if candle.close_time <= detected_at]
    if not baseline_candles or baseline_candles[-1].close <= 0:
        return AnomalyOutcome(status=AnomalyOutcomeStatus.SKIPPED_NO_BASELINE)
    baseline = baseline_candles[-1]
    if detected_at - baseline.close_time > step:
        # 基准价过旧 = 异动发生前就有缺口，基准不可信。
        return AnomalyOutcome(status=AnomalyOutcomeStatus.SKIPPED_DATA_GAP)

    in_window = [candle for candle in ordered if detected_at < candle.close_time <= window_end]
    if not in_window:
        return AnomalyOutcome(status=AnomalyOutcomeStatus.SKIPPED_NO_ENDPOINT)
    if in_window[0].open_time > detected_at:
        # 第一根窗口内 K 线开在异动之后 = 异动附近缺根。
        return AnomalyOutcome(status=AnomalyOutcomeStatus.SKIPPED_DATA_GAP)
    for previous, current in itertools.pairwise(in_window):
        if current.open_time - previous.open_time != step:
            return AnomalyOutcome(status=AnomalyOutcomeStatus.SKIPPED_DATA_GAP)
    endpoint = in_window[-1]
    if window_end - endpoint.close_time > step:
        # 终点陈旧超过一根 = 窗口末尾缺根，收益区间被截短。
        return AnomalyOutcome(status=AnomalyOutcomeStatus.SKIPPED_DATA_GAP)

    return_pct = (endpoint.close - baseline.close) / baseline.close * Decimal("100")
    label = direction_label(float(return_pct), threshold_pct=float(threshold_pct))
    is_correct = (predicted == PredictedDirection.LONG and label == DirectionLabel.UP) or (
        predicted == PredictedDirection.SHORT and label == DirectionLabel.DOWN
    )
    return AnomalyOutcome(
        status=AnomalyOutcomeStatus.EVALUATED,
        return_pct=return_pct,
        actual_label=label,
        is_correct=is_correct,
        baseline_close_time=baseline.close_time,
        endpoint_close_time=endpoint.close_time,
    )


# ============================================================================
# 重叠窗口去重（PRD 33.7.1）
# ============================================================================


def dedupe_overlapping_windows(
    windows: Sequence[tuple[dt.datetime, dt.datetime]],
    *,
    overlap_threshold: float = float(OVERLAP_RATIO_THRESHOLD),
) -> list[int]:
    """返回互不重叠样本的下标（保留最早者，升序）。

    判定口径与 PRD 33.7.1 一致：交集时长 / 较短窗口时长 **≥** 阈值即重叠。
    不套用「每组最多 3 条」上限（见模块文档）。
    """
    order = sorted(range(len(windows)), key=lambda index: (windows[index][0], index))
    kept: list[int] = []
    for index in order:
        window = windows[index]
        if any(window_overlap_ratio(window, windows[other]) >= overlap_threshold for other in kept):
            continue
        kept.append(index)
    return sorted(kept)
