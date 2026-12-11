"""历史相似行情检索（PRD 6.1）：纯函数、可解释、确定性。

设计约束：

- **只用已收盘 K 线**，且只使用窗口内部的数据（不读取窗口之后的任何值），
  从结构上避免未来数据泄漏；
- **确定性**：同样的输入必然得到同样的排序与 ID，不引入随机性；
- **可解释**：相似度由三个分量加权，分项随结果返回；
- **缺口过滤**：窗口内 K 线必须按周期连续，否则整窗丢弃并计数；
- 相似度只是历史形态对照，**不代表未来必然重复**。
"""

from __future__ import annotations

import datetime as dt
import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import fmean

#: 算法口径版本；权重、特征、窗口规则变更时必须升级。
FORMULA_VERSION = "research-similarity-1.0.0"

#: 默认窗口长度（根）。
DEFAULT_WINDOW_BARS = 24
#: 窗口长度允许范围。
MIN_WINDOW_BARS = 5
MAX_WINDOW_BARS = 200
#: 低于该相似度的窗口不作为结果返回。
DEFAULT_MIN_SIMILARITY = 0.5
#: 分量权重（和为 1）。
WEIGHTS: dict[str, float] = {"shape": 0.6, "volatility": 0.2, "volume": 0.2}

#: 结果排序与摘要使用的中文状态标签。
REGIME_LABELS: dict[str, str] = {
    "TREND_UP": "上升趋势",
    "TREND_DOWN": "下降趋势",
    "RANGE": "震荡",
}


@dataclass(frozen=True, slots=True)
class ResearchBar:
    """相似检索所需的最小 K 线视图（已收盘）。"""

    open_time: dt.datetime
    close_time: dt.datetime
    close: float
    volume: float


@dataclass(frozen=True, slots=True)
class WindowFeatures:
    """一个窗口的可解释特征。"""

    shape: tuple[float, ...]
    volatility: float
    mean_volume: float
    total_return: float
    max_drawdown: float
    efficiency: float
    regime: str


@dataclass(frozen=True, slots=True)
class SimilarWindow:
    """一个通过筛选的历史相似窗口。"""

    start_index: int
    end_index: int
    open_time: dt.datetime
    occurred_at: dt.datetime
    similarity: float
    shape: float
    volatility: float
    volume: float
    regime: str
    summary: str
    total_return: float
    max_drawdown: float


@dataclass(frozen=True, slots=True)
class SimilaritySearch:
    """检索结果与统计；``status`` 由调用方映射为 HTTP 状态字段。"""

    matches: tuple[SimilarWindow, ...]
    query_regime: str | None
    candles_considered: int
    windows_evaluated: int
    windows_rejected_gap: int
    insufficient_reason: str | None
    no_match_reason: str | None


def _log_returns(closes: Sequence[float]) -> list[float]:
    out: list[float] = []
    for previous, current in itertools.pairwise(closes):
        if previous <= 0 or current <= 0:
            out.append(0.0)
        else:
            out.append(math.log(current / previous))
    return out


def _stdev(values: Sequence[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = fmean(values)
    return math.sqrt(sum((value - mean) ** 2 for value in values) / len(values))


def _shape_vector(closes: Sequence[float]) -> tuple[float, ...]:
    """对数价格路径（相对首根）并 z 标准化。"""
    base = closes[0]
    if base <= 0:
        return tuple(0.0 for _ in closes[1:])
    raw = [math.log(value / base) if value > 0 else 0.0 for value in closes[1:]]
    if not raw:
        return ()
    mean = fmean(raw)
    std = _stdev(raw)
    if std == 0.0:
        return tuple(0.0 for _ in raw)
    return tuple((value - mean) / std for value in raw)


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    """余弦相似度；全零向量之间的相似度定义为 1（同为平坦路径）。"""
    if len(a) != len(b):
        raise ValueError("向量长度必须一致")
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 and norm_b == 0.0:
        return 1.0
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return sum(x * y for x, y in zip(a, b, strict=True)) / (norm_a * norm_b)


def _ratio_similarity(a: float, b: float) -> float:
    """两个非负标量的相近度：``min / max``；两者均为 0 视为完全一致。"""
    a, b = abs(a), abs(b)
    largest = max(a, b)
    if largest == 0.0:
        return 1.0
    return min(a, b) / largest


def _max_drawdown(closes: Sequence[float]) -> float:
    peak = closes[0]
    worst = 0.0
    for value in closes:
        peak = max(peak, value)
        if peak > 0:
            worst = min(worst, value / peak - 1.0)
    return worst


def _efficiency(closes: Sequence[float]) -> float:
    """方向效率：净变动 / 路径总长度（0–1），用于区分趋势与震荡。"""
    moves = [abs(current - previous) for previous, current in itertools.pairwise(closes)]
    path = sum(moves)
    if path == 0.0:
        return 0.0
    return abs(closes[-1] - closes[0]) / path


def classify_regime(closes: Sequence[float]) -> str:
    """窗口内的 K 线市场状态：趋势方向按净变动符号，效率低视为震荡。"""
    if len(closes) < 2:
        return "RANGE"
    efficiency = _efficiency(closes)
    if efficiency < 0.5:
        return "RANGE"
    return "TREND_UP" if closes[-1] >= closes[0] else "TREND_DOWN"


def extract_features(bars: Sequence[ResearchBar]) -> WindowFeatures:
    """提取窗口特征；调用方保证 ``len(bars) >= 2``。"""
    closes = [bar.close for bar in bars]
    log_returns = _log_returns(closes)
    return WindowFeatures(
        shape=_shape_vector(closes),
        volatility=_stdev(log_returns),
        mean_volume=fmean(bar.volume for bar in bars),
        total_return=(closes[-1] / closes[0] - 1.0) if closes[0] > 0 else 0.0,
        max_drawdown=_max_drawdown(closes),
        efficiency=_efficiency(closes),
        regime=classify_regime(closes),
    )


def compare(query: WindowFeatures, candidate: WindowFeatures) -> tuple[float, float, float, float]:
    """返回 ``(总分, 形态, 波动, 量能)``；形态余弦负相关截断为 0。"""
    shape = max(0.0, _cosine(query.shape, candidate.shape))
    volatility = _ratio_similarity(query.volatility, candidate.volatility)
    volume = _ratio_similarity(query.mean_volume, candidate.mean_volume)
    total = (
        WEIGHTS["shape"] * shape
        + WEIGHTS["volatility"] * volatility
        + WEIGHTS["volume"] * volume
    )
    return (
        round(total, 6),
        round(shape, 6),
        round(volatility, 6),
        round(volume, 6),
    )


def _is_gap_free(bars: Sequence[ResearchBar], period: dt.timedelta) -> bool:
    return all(
        current.open_time - previous.open_time == period
        for previous, current in itertools.pairwise(bars)
    )


def _summary(
    *,
    timeframe: str,
    window_bars: int,
    similarity: float,
    shape: float,
    volatility: float,
    volume: float,
    total_return: float,
    max_drawdown: float,
    regime: str,
) -> str:
    return (
        f"{window_bars} 根 {timeframe} 窗口，综合相似度 {similarity:.0%}"
        f"（形态 {shape:.0%} / 波动 {volatility:.0%} / 量能 {volume:.0%}）；"
        f"区间涨跌 {total_return:+.2%}，最大回撤 {max_drawdown:.2%}，"
        f"市场状态 {REGIME_LABELS.get(regime, regime)}。"
    )


def find_similar_windows(
    bars: Sequence[ResearchBar],
    *,
    window_bars: int = DEFAULT_WINDOW_BARS,
    limit: int = 20,
    min_similarity: float = DEFAULT_MIN_SIMILARITY,
    period: dt.timedelta,
    timeframe: str = "1h",
) -> SimilaritySearch:
    """在 ``bars``（按 open_time 升序、全部已收盘）里检索与最新窗口相似的历史窗口。

    - 查询窗口固定为**最后 ``window_bars`` 根**；
    - 候选窗口必须完全早于查询窗口（不重叠），且窗口内无缺口；
    - 结果按相似度降序、发生时间降序、起始时间升序稳定排序；
    - 已接受窗口的**重叠候选被抑制**，避免同一段行情占满结果。
    """
    if window_bars < MIN_WINDOW_BARS:
        raise ValueError(f"window_bars 必须 >= {MIN_WINDOW_BARS}")
    if not 0.0 <= min_similarity <= 1.0:
        raise ValueError("min_similarity 必须在 0–1 之间")
    if limit < 1:
        raise ValueError("limit 必须 >= 1")

    total = len(bars)
    if total < window_bars * 2:
        return SimilaritySearch(
            matches=(),
            query_regime=None,
            candles_considered=total,
            windows_evaluated=0,
            windows_rejected_gap=0,
            insufficient_reason=(
                f"已收盘 K 线不足：需要至少 {window_bars * 2} 根（查询窗口 + 一个历史窗口），"
                f"当前 {total} 根。"
            ),
            no_match_reason=None,
        )

    query_start = total - window_bars
    query_bars = bars[query_start:]
    if not _is_gap_free(query_bars, period):
        return SimilaritySearch(
            matches=(),
            query_regime=None,
            candles_considered=total,
            windows_evaluated=0,
            windows_rejected_gap=0,
            insufficient_reason="查询窗口内存在 K 线缺口，无法构造可比的基准窗口。",
            no_match_reason=None,
        )

    query_features = extract_features(query_bars)

    evaluated = 0
    rejected_gap = 0
    candidates: list[tuple[int, int, WindowFeatures, float, float, float, float]] = []
    for start in range(0, query_start - window_bars + 1):
        end = start + window_bars
        window = bars[start:end]
        if not _is_gap_free(window, period):
            rejected_gap += 1
            continue
        evaluated += 1
        features = extract_features(window)
        score, shape, volatility, volume = compare(query_features, features)
        candidates.append((start, end - 1, features, score, shape, volatility, volume))

    # 稳定排序：相似度降序 → 发生时间降序 → 起始时间升序。
    candidates.sort(key=lambda item: (-item[3], -bars[item[1]].close_time.timestamp(), item[0]))

    accepted: list[tuple[int, int]] = []
    matches: list[SimilarWindow] = []
    for start, end, features, score, shape, volatility, volume in candidates:
        if score < min_similarity:
            continue
        if any(start <= other_end and end >= other_start for other_start, other_end in accepted):
            continue
        accepted.append((start, end))
        matches.append(
            SimilarWindow(
                start_index=start,
                end_index=end,
                open_time=bars[start].open_time,
                occurred_at=bars[end].close_time,
                similarity=score,
                shape=shape,
                volatility=volatility,
                volume=volume,
                regime=features.regime,
                summary=_summary(
                    timeframe=timeframe,
                    window_bars=window_bars,
                    similarity=score,
                    shape=shape,
                    volatility=volatility,
                    volume=volume,
                    total_return=features.total_return,
                    max_drawdown=features.max_drawdown,
                    regime=features.regime,
                ),
                total_return=features.total_return,
                max_drawdown=features.max_drawdown,
            )
        )
        if len(matches) >= limit:
            break

    no_match_reason = None
    if not matches:
        no_match_reason = (
            f"没有相似度 >= {min_similarity:.2f} 的非重叠历史窗口；"
            "可扩大回看范围或降低窗口要求后重试。"
        )

    return SimilaritySearch(
        matches=tuple(matches),
        query_regime=query_features.regime,
        candles_considered=total,
        windows_evaluated=evaluated,
        windows_rejected_gap=rejected_gap,
        insufficient_reason=None,
        no_match_reason=no_match_reason,
    )


__all__ = [
    "DEFAULT_MIN_SIMILARITY",
    "DEFAULT_WINDOW_BARS",
    "FORMULA_VERSION",
    "MAX_WINDOW_BARS",
    "MIN_WINDOW_BARS",
    "REGIME_LABELS",
    "WEIGHTS",
    "ResearchBar",
    "SimilarWindow",
    "SimilaritySearch",
    "WindowFeatures",
    "classify_regime",
    "compare",
    "extract_features",
    "find_similar_windows",
]
