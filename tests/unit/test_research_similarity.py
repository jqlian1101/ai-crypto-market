"""历史相似行情检索的纯函数测试（PRD 6.1）。

锁定三类不变量：

1. 确定性：同样输入 → 同样排序与分数；
2. 无未来泄漏：候选窗口完全早于查询窗口（由构造保证），特征只读窗口内部；
3. 可解释：相似度由形态/波动/量能三项加权，分项可复核。
"""

from __future__ import annotations

import datetime as dt
import itertools
import math

import pytest

from aicrypto.domain.research.similarity import (
    DEFAULT_WINDOW_BARS,
    WEIGHTS,
    ResearchBar,
    classify_regime,
    compare,
    extract_features,
    find_similar_windows,
)

UTC = dt.UTC
BASE = dt.datetime(2026, 1, 1, tzinfo=UTC)
PERIOD = dt.timedelta(hours=1)


def _bars(closes: list[float], *, volumes: list[float] | None = None) -> list[ResearchBar]:
    volumes = volumes or [100.0] * len(closes)
    return [
        ResearchBar(
            open_time=BASE + i * PERIOD,
            close_time=BASE + (i + 1) * PERIOD,
            close=close,
            volume=volume,
        )
        for i, (close, volume) in enumerate(zip(closes, volumes, strict=True))
    ]


def _wave(n: int, *, start: float = 100.0, drift: float = 1.0) -> list[float]:
    """确定性的正弦+漂移价格序列。"""
    return [start + drift * i + 5 * math.sin(i / 2) for i in range(n)]


def test_insufficient_data_returns_reason_not_fake_matches() -> None:
    search = find_similar_windows(_bars(_wave(10)), window_bars=24, period=PERIOD)
    assert search.matches == ()
    assert search.insufficient_reason is not None
    assert search.windows_evaluated == 0
    assert search.candles_considered == 10


def test_identical_pattern_is_found_with_high_similarity() -> None:
    pattern = _wave(DEFAULT_WINDOW_BARS)
    # 两段完全相同的形态，最后一段作为查询窗口。
    closes = pattern + [p * 2 for p in pattern] + pattern
    search = find_similar_windows(_bars(closes), window_bars=DEFAULT_WINDOW_BARS, period=PERIOD)
    assert search.matches
    best = search.matches[0]
    assert best.similarity == pytest.approx(1.0)
    assert best.shape == pytest.approx(1.0)
    # 最新的一段（与查询窗口完全相同）被接受
    assert best.end_index == 2 * DEFAULT_WINDOW_BARS - 1


def test_candidates_do_not_overlap_query_window() -> None:
    search = find_similar_windows(
        _bars(_wave(200)), window_bars=DEFAULT_WINDOW_BARS, period=PERIOD, limit=100
    )
    query_start = 200 - DEFAULT_WINDOW_BARS
    assert search.matches
    for match in search.matches:
        assert match.end_index < query_start


def test_accepted_windows_do_not_overlap_each_other() -> None:
    search = find_similar_windows(
        _bars(_wave(300)), window_bars=DEFAULT_WINDOW_BARS, period=PERIOD, limit=100
    )
    spans = sorted((match.start_index, match.end_index) for match in search.matches)
    for (_, prev_end), (next_start, _) in itertools.pairwise(spans):
        assert next_start > prev_end


def test_gap_windows_are_rejected_and_counted() -> None:
    bars = _bars(_wave(120))
    # 去掉第 10 根制造缺口
    del bars[10]
    search = find_similar_windows(bars, window_bars=10, period=PERIOD)
    assert search.windows_rejected_gap >= 1
    # 含缺口的窗口不得出现在结果里
    for match in search.matches:
        window = bars[match.start_index : match.end_index + 1]
        assert all(
            b.open_time - a.open_time == PERIOD for a, b in itertools.pairwise(window)
        )


def test_query_window_gap_yields_insufficient() -> None:
    bars = _bars(_wave(60))
    del bars[-5]
    search = find_similar_windows(bars, window_bars=10, period=PERIOD)
    assert search.matches == ()
    assert search.insufficient_reason is not None
    assert "缺口" in search.insufficient_reason


def test_results_sorted_by_similarity_desc() -> None:
    search = find_similar_windows(
        _bars(_wave(400)),
        window_bars=DEFAULT_WINDOW_BARS,
        period=PERIOD,
        limit=50,
        min_similarity=0.0,
    )
    scores = [match.similarity for match in search.matches]
    assert scores == sorted(scores, reverse=True)


def test_deterministic_across_calls() -> None:
    bars = _bars(_wave(200))
    first = find_similar_windows(bars, window_bars=DEFAULT_WINDOW_BARS, period=PERIOD)
    second = find_similar_windows(bars, window_bars=DEFAULT_WINDOW_BARS, period=PERIOD)
    assert [(m.start_index, m.similarity) for m in first.matches] == [
        (m.start_index, m.similarity) for m in second.matches
    ]


def test_min_similarity_filters_and_reports_no_match() -> None:
    search = find_similar_windows(
        _bars(_wave(100)), window_bars=10, period=PERIOD, min_similarity=1.0
    )
    # 只有完全相同的窗口才可能 1.0，这里大概率没有 → 但无论是否有都必须有解释
    if not search.matches:
        assert search.no_match_reason is not None


def test_limit_is_respected() -> None:
    search = find_similar_windows(
        _bars(_wave(400)),
        window_bars=DEFAULT_WINDOW_BARS,
        period=PERIOD,
        limit=3,
        min_similarity=0.0,
    )
    assert len(search.matches) <= 3


def test_weights_sum_to_one() -> None:
    assert sum(WEIGHTS.values()) == pytest.approx(1.0)


def test_compare_is_bounded_and_explainable() -> None:
    features_a = extract_features(_bars(_wave(DEFAULT_WINDOW_BARS)))
    features_b = extract_features(_bars(_wave(DEFAULT_WINDOW_BARS, start=50.0)))
    total, shape, volatility, volume = compare(features_a, features_b)
    assert 0.0 <= total <= 1.0
    assert 0.0 <= shape <= 1.0
    assert 0.0 <= volatility <= 1.0
    assert 0.0 <= volume <= 1.0
    expected = (
        WEIGHTS["shape"] * shape
        + WEIGHTS["volatility"] * volatility
        + WEIGHTS["volume"] * volume
    )
    assert total == pytest.approx(expected, abs=1e-6)


def test_compare_degenerate_flat_paths() -> None:
    flat = extract_features(_bars([100.0] * DEFAULT_WINDOW_BARS))
    total, shape, _volatility, _volume = compare(flat, flat)
    assert shape == pytest.approx(1.0)
    assert total == pytest.approx(1.0)


def test_features_use_only_window_internal_data() -> None:
    closes = _wave(2 * DEFAULT_WINDOW_BARS)
    window = _bars(closes[:DEFAULT_WINDOW_BARS])
    longer = _bars(closes)  # 后续数据不得影响前一个窗口的特征
    assert extract_features(window) == extract_features(longer[:DEFAULT_WINDOW_BARS])


def test_extract_features_reports_return_drawdown_regime() -> None:
    features = extract_features(_bars([100.0, 110.0, 120.0, 130.0]))
    assert features.total_return == pytest.approx(0.3)
    assert features.max_drawdown == pytest.approx(0.0)
    assert features.regime == "TREND_UP"


@pytest.mark.parametrize(
    ("closes", "expected"),
    [
        ([100.0, 101.0, 102.0, 103.0], "TREND_UP"),
        ([100.0, 99.0, 98.0, 97.0], "TREND_DOWN"),
        ([100.0, 102.0, 99.0, 101.0], "RANGE"),
    ],
)
def test_classify_regime(closes: list[float], expected: str) -> None:
    assert classify_regime(closes) == expected


def test_invalid_parameters_raise() -> None:
    with pytest.raises(ValueError):
        find_similar_windows(_bars(_wave(100)), window_bars=1, period=PERIOD)
    with pytest.raises(ValueError):
        find_similar_windows(_bars(_wave(100)), window_bars=10, period=PERIOD, min_similarity=2.0)
    with pytest.raises(ValueError):
        find_similar_windows(_bars(_wave(100)), window_bars=10, period=PERIOD, limit=0)


def test_summary_is_human_readable() -> None:
    pattern = _wave(DEFAULT_WINDOW_BARS)
    search = find_similar_windows(
        _bars(pattern + pattern), window_bars=DEFAULT_WINDOW_BARS, period=PERIOD
    )
    assert search.matches
    summary = search.matches[0].summary
    assert "相似度" in summary
    assert "形态" in summary and "波动" in summary and "量能" in summary
