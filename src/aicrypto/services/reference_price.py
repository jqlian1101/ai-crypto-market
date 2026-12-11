"""基准价 P0 的共享取价口径（PRD 33.2）。

``P0 = 同一标的与市场中，published_at 当时已接收的最新有效成交价格``：

- 交易所时间 ``exchange_ts`` 与本地接收时间 ``received_at`` **均不得晚于**
  ``published_at``（不使用事后补到的价格，也不使用交易所时间在未来的成交）；
- 两者的搜索窗口均为 ``published_at - REFERENCE_PRICE_MAX_STALENESS_SECONDS``
  到 ``published_at``（当前 5 秒，见
  :data:`aicrypto.domain.evaluation.evaluation_spec.REFERENCE_PRICE_MAX_STALENESS_SECONDS`），
  迟到入库的旧成交同样被排除；
- 只接受 ``price > 0`` 的有效成交；
- 取窗口内 ``received_at`` 最新的一条。

返回的 ``at`` 是**本地接收时刻** ``received_at``（PRD 33.2 要求保存接收时间引用，
新鲜度也按接收时刻判定）；``exchange_ts`` 另外受同一窗口约束，但不作为 ``at``。

信号登记与预测登记**必须共用这里**，各自再写一份查询迟早会漂移出
两种「基准价」口径。
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import and_, desc, select
from sqlalchemy.orm import Session

from aicrypto.domain.evaluation.evaluation_spec import (
    REFERENCE_PRICE_MAX_STALENESS_SECONDS,
)
from aicrypto.infrastructure.database.models.market import MarketTrade


@dataclass(frozen=True, slots=True)
class ReferencePrice:
    """冻结的基准价及其来源信息。"""

    price: Decimal
    at: dt.datetime
    """本地接收时刻 ``received_at``（PRD 33.2 的新鲜度与落库口径）。"""
    source: str


def get_reference_price(
    db: Session,
    *,
    symbol: str,
    market_type: str,
    published_at: dt.datetime,
) -> ReferencePrice | None:
    """取 ``published_at`` 当时已接收的最新有效成交价。

    SQL 层面同时约束：

    - ``received_at`` 与 ``exchange_ts`` 都落在
      ``[published_at - 5s, published_at]``：排除未来成交与迟到入库的旧成交；
    - ``price > 0``：排除非正的脏数据。

    返回 ``None`` 表示发布前 5 秒内没有可用成交；调用方必须显式处理
    （PRD 33.2：数据缺失或陈旧标记 ``SKIPPED_NO_BASE``，不得伪造价格）。
    数据库故障照常抛出，不在这里吞掉。
    """
    window_start = published_at - dt.timedelta(seconds=REFERENCE_PRICE_MAX_STALENESS_SECONDS)

    stmt = (
        select(MarketTrade)
        .where(
            and_(
                MarketTrade.symbol == symbol,
                MarketTrade.market_type == market_type,
                MarketTrade.received_at <= published_at,
                MarketTrade.received_at >= window_start,
                MarketTrade.exchange_ts <= published_at,
                MarketTrade.exchange_ts >= window_start,
                MarketTrade.price > 0,
            )
        )
        .order_by(desc(MarketTrade.received_at))
        .limit(1)
    )

    trade = db.execute(stmt).scalar_one_or_none()
    if trade is None:
        return None
    return ReferencePrice(price=trade.price, at=trade.received_at, source="market_trades")


__all__ = ["ReferencePrice", "get_reference_price"]
