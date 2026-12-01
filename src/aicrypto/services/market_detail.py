"""单资产详情聚合（市场详情页）。

每个区块独立返回：某一块缺数据时该块为 ``None``，其余块照常返回，
前端据此对缺失区块显示「数据缺失」而不是 0 或上一次的值（PRD 35.5）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from aicrypto.infrastructure.database.models.market import (
    FundingHistory,
    OpenInterestHistory,
    OrderbookSnapshot,
)
from aicrypto.services import market

#: 详情页展示的周期（与 ``market.ALLOWED_TIMEFRAMES`` 对齐）。
DETAIL_TIMEFRAMES: tuple[str, ...] = ("5m", "15m", "1h", "4h")
#: 详情页默认 K 线根数（主图）。
DEFAULT_CANDLE_LIMIT = 120


def _orderbook_summary(
    db: Session, *, symbol: str, market_type: str, as_of: datetime
) -> dict[str, Any] | None:
    row = db.execute(
        select(OrderbookSnapshot)
        .where(
            OrderbookSnapshot.symbol == symbol,
            OrderbookSnapshot.market_type == market_type,
            OrderbookSnapshot.captured_at <= as_of,
        )
        .order_by(desc(OrderbookSnapshot.captured_at))
        .limit(1)
    ).scalar_one_or_none()
    if row is None:
        return None
    return {
        "captured_at": row.captured_at.isoformat(),
        "best_bid": str(row.best_bid),
        "best_ask": str(row.best_ask),
        "spread_bps": str(row.spread_bps),
        "bid_qty_sum": str(row.bid_qty_sum),
        "ask_qty_sum": str(row.ask_qty_sum),
    }


def _derivatives_summary(
    db: Session, *, symbol: str, market_type: str, as_of: datetime
) -> dict[str, Any] | None:
    """衍生品摘要：最新持仓量与资金费率。仅 USDM 合约有意义。"""
    if market_type != "USDM_FUTURES":
        return None

    oi = db.execute(
        select(OpenInterestHistory)
        .where(
            OpenInterestHistory.symbol == symbol,
            OpenInterestHistory.market_type == market_type,
            OpenInterestHistory.ts <= as_of,
        )
        .order_by(desc(OpenInterestHistory.ts))
        .limit(1)
    ).scalar_one_or_none()
    funding = db.execute(
        select(FundingHistory)
        .where(
            FundingHistory.symbol == symbol,
            FundingHistory.market_type == market_type,
            FundingHistory.funding_time <= as_of,
        )
        .order_by(desc(FundingHistory.funding_time))
        .limit(1)
    ).scalar_one_or_none()

    if oi is None and funding is None:
        return None
    return {
        "open_interest": None if oi is None else str(oi.open_interest),
        "open_interest_ts": None if oi is None else oi.ts.isoformat(),
        "funding_rate": None if funding is None else str(funding.funding_rate),
        "funding_time": None if funding is None else funding.funding_time.isoformat(),
        "mark_price": None if funding is None else str(funding.mark_price),
    }


def market_detail(
    db: Session,
    *,
    symbol: str,
    market_type: str,
    timeframe: str,
    limit: int,
    as_of: datetime,
) -> dict[str, Any]:
    """组装详情：多周期概览 + 主图 K 线 + 盘口 + 衍生品。"""
    normalized_symbol = symbol.strip().upper()
    normalized_type = market.normalize_market_type(market_type)

    overview = market.market_overview(
        db, symbol=normalized_symbol, market_type=normalized_type, as_of=as_of
    )

    series = market.list_candles(
        db,
        symbol=normalized_symbol,
        market_type=normalized_type,
        timeframe=timeframe,
        limit=limit,
        as_of=as_of,
    )

    return {
        "symbol": normalized_symbol,
        "market_type": normalized_type,
        "as_of": as_of.isoformat(),
        "timeframes": overview["timeframes"],
        "candles": series,
        "orderbook": _orderbook_summary(
            db, symbol=normalized_symbol, market_type=normalized_type, as_of=as_of
        ),
        "derivatives": _derivatives_summary(
            db, symbol=normalized_symbol, market_type=normalized_type, as_of=as_of
        ),
    }
