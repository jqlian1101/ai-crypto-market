"""历史相似行情检索用例（PRD 6.1）。

职责：校验并规范化入参 → 只取**已收盘且不晚于 ``as_of``** 的 K 线 →
交给纯领域函数做确定性相似度检索 → 组装可解释的响应。

**禁止未来泄漏**：SQL 过滤 ``is_closed`` 与 ``close_time <= as_of``，
并在 Python 侧再次兜底丢弃越界行（双重保护，测试可验证）。
"""

from __future__ import annotations

import datetime as dt
import re
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from aicrypto.common.errors import AICryptoError, ErrorCode
from aicrypto.domain.market.quality import interval_seconds
from aicrypto.domain.research.similarity import (
    DEFAULT_MIN_SIMILARITY,
    FORMULA_VERSION,
    MAX_WINDOW_BARS,
    MIN_WINDOW_BARS,
    WEIGHTS,
    ResearchBar,
    find_similar_windows,
)
from aicrypto.infrastructure.database.models.market import MarketCandle
from aicrypto.services.market import normalize_market_type

#: 研究检索允许的周期。
RESEARCH_TIMEFRAMES: tuple[str, ...] = ("5m", "15m", "1h", "4h")
#: 默认周期与市场类型（前端只传 symbol / lookback_days / limit）。
DEFAULT_TIMEFRAME = "1h"
DEFAULT_MARKET_TYPE = "SPOT"
#: 回看上限（天）。
MAX_LOOKBACK_DAYS = 365
#: 单次扫描的 K 线上限，防止长回看 × 短周期拖垮请求。
MAX_SCAN_BARS = 20_000
#: 研究结果免责声明（PRD 6.1：仅用于研究参考，不代表未来必然重复）。
DISCLAIMER = "相似行情检索仅用于研究参考，不代表未来必然重复。"

_SYMBOL_PATTERN = re.compile(r"^[A-Z0-9]{5,32}$")


def normalize_symbol(value: str) -> str:
    """币种规范化：去空白、大写、去掉常见分隔符（``BTC/USDT`` → ``BTCUSDT``）。"""
    normalized = value.strip().upper().replace("/", "").replace("-", "").replace(" ", "")
    if not _SYMBOL_PATTERN.fullmatch(normalized):
        raise AICryptoError(
            ErrorCode.COMMON_VALIDATION_FAILED,
            message="symbol 非法",
            details={"symbol": value, "expected": "字母数字交易对，如 BTCUSDT"},
        )
    return normalized


def _validate_timeframe(value: str) -> str:
    normalized = value.strip().lower()
    if normalized not in RESEARCH_TIMEFRAMES:
        raise AICryptoError(
            ErrorCode.COMMON_VALIDATION_FAILED,
            message="timeframe 非法",
            details={"timeframe": value, "allowed": list(RESEARCH_TIMEFRAMES)},
        )
    return normalized


def _window_id(
    *, symbol: str, market_type: str, timeframe: str, start: datetime
) -> str:
    """确定性窗口 ID：同一窗口在任何一次查询里都得到同一个值。"""
    return f"rw_{symbol}_{market_type}_{timeframe}_{start.strftime('%Y%m%dT%H%M%SZ')}"


def _load_closed_bars(
    db: Session,
    *,
    symbol: str,
    market_type: str,
    timeframe: str,
    start: datetime,
    as_of: datetime,
) -> list[ResearchBar]:
    """取 ``[start, as_of]`` 内已收盘的 K 线（升序，最多 ``MAX_SCAN_BARS`` 根）。"""
    stmt = (
        select(MarketCandle)
        .where(
            MarketCandle.symbol == symbol,
            MarketCandle.market_type == market_type,
            MarketCandle.timeframe == timeframe,
            MarketCandle.is_closed.is_(True),
            MarketCandle.close_time <= as_of,
            MarketCandle.open_time >= start,
        )
        .order_by(MarketCandle.open_time.desc())
        .limit(MAX_SCAN_BARS)
    )
    rows = list(db.execute(stmt).scalars())
    rows.reverse()  # 升序
    bars: list[ResearchBar] = []
    for row in rows:
        # 双重防线：即便查询条件被改写，也不让未来/未收盘数据进入检索。
        if not row.is_closed or row.close_time > as_of or row.open_time < start:
            continue
        bars.append(
            ResearchBar(
                open_time=row.open_time,
                close_time=row.close_time,
                close=float(row.close),
                volume=float(row.volume),
            )
        )
    return bars


def similar_research(
    db: Session,
    *,
    symbol: str,
    market_type: str,
    timeframe: str,
    lookback_days: int,
    limit: int,
    window_bars: int,
    as_of: dt.datetime,
) -> dict[str, Any]:
    """相似行情检索用例，返回可直接序列化的 ``data``。"""
    normalized_symbol = normalize_symbol(symbol)
    normalized_type = normalize_market_type(market_type)
    normalized_timeframe = _validate_timeframe(timeframe)

    if not 1 <= lookback_days <= MAX_LOOKBACK_DAYS:
        raise AICryptoError(
            ErrorCode.COMMON_VALIDATION_FAILED,
            message=f"lookback_days 必须在 1–{MAX_LOOKBACK_DAYS} 之间",
            details={"lookback_days": lookback_days},
        )
    if not 1 <= limit <= 100:
        raise AICryptoError(
            ErrorCode.COMMON_VALIDATION_FAILED,
            message="limit 必须在 1–100 之间",
            details={"limit": limit},
        )
    if not MIN_WINDOW_BARS <= window_bars <= MAX_WINDOW_BARS:
        raise AICryptoError(
            ErrorCode.COMMON_VALIDATION_FAILED,
            message=f"window_bars 必须在 {MIN_WINDOW_BARS}–{MAX_WINDOW_BARS} 之间",
            details={"window_bars": window_bars},
        )

    start = as_of - dt.timedelta(days=lookback_days)
    bars = _load_closed_bars(
        db,
        symbol=normalized_symbol,
        market_type=normalized_type,
        timeframe=normalized_timeframe,
        start=start,
        as_of=as_of,
    )

    search = find_similar_windows(
        bars,
        window_bars=window_bars,
        limit=limit,
        min_similarity=DEFAULT_MIN_SIMILARITY,
        period=dt.timedelta(seconds=interval_seconds(normalized_timeframe)),
        timeframe=normalized_timeframe,
    )

    matches = [
        {
            "id": _window_id(
                symbol=normalized_symbol,
                market_type=normalized_type,
                timeframe=normalized_timeframe,
                start=match.open_time,
            ),
            "symbol": normalized_symbol,
            "similarity": match.similarity,
            "occurred_at": match.occurred_at.isoformat(),
            "regime": match.regime,
            "summary": match.summary,
            "components": {
                "shape": match.shape,
                "volatility": match.volatility,
                "volume": match.volume,
            },
        }
        for match in search.matches
    ]

    if search.insufficient_reason is not None:
        status = "INSUFFICIENT_DATA"
        reason = search.insufficient_reason
    elif not matches:
        status = "NO_MATCHES"
        reason = search.no_match_reason
    else:
        status = "OK"
        reason = None

    return {
        "matches": matches,
        "query": {
            "symbol": normalized_symbol,
            "market_type": normalized_type,
            "timeframe": normalized_timeframe,
            "lookback_days": lookback_days,
            "limit": limit,
            "window_bars": window_bars,
        },
        "status": status,
        "reason": reason,
        "query_regime": search.query_regime,
        "candles_considered": search.candles_considered,
        "windows_evaluated": search.windows_evaluated,
        "windows_rejected_gap": search.windows_rejected_gap,
        "algorithm": {
            "formula_version": FORMULA_VERSION,
            "window_bars": window_bars,
            "min_similarity": DEFAULT_MIN_SIMILARITY,
            "weights": dict(WEIGHTS),
            "features": ["shape", "volatility", "volume"],
            "overlap_suppression": True,
            "max_scan_bars": MAX_SCAN_BARS,
        },
        "disclaimer": DISCLAIMER,
    }


__all__ = [
    "DEFAULT_MARKET_TYPE",
    "DEFAULT_TIMEFRAME",
    "DISCLAIMER",
    "MAX_LOOKBACK_DAYS",
    "MAX_SCAN_BARS",
    "RESEARCH_TIMEFRAMES",
    "normalize_symbol",
    "similar_research",
]
