"""数据保留清理的 PostgreSQL 集成测试（PRD 27.3 / 27.4，L-03 / L-04）。

需设置 ``ANOMALY_TEST_DATABASE_URL``（已执行迁移的测试库）。
使用专属测试符号并在事务内回滚，且 ``run_retention`` 限定到该符号，
不会触碰共享库里的其他真实数据。

**核心断言**：

- 过期成交先聚合进特征表（买卖方向与数量正确），再从原始表删除；
- 未过期成交保留，不被聚合也不被删除；
- 过期盘口直接删除，未过期盘口保留；
- 重复执行结果不变（幂等，补跑安全）。
"""

from __future__ import annotations

import datetime as dt
import os
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from aicrypto.config.settings import Settings
from aicrypto.infrastructure.database.models.market import (
    MarketTrade,
    MarketTradeMinuteFeature,
    OrderbookSnapshot,
)
from aicrypto.services.retention import run_retention

pytestmark = pytest.mark.integration

SYMBOL = "ZZRETENTIONUSDT"
MARKET = "USDM_FUTURES"
AS_OF = dt.datetime(2026, 11, 28, 12, 0, tzinfo=dt.UTC)
TRADE_DAYS = 90
BOOK_DAYS = 30


def _settings() -> Settings:
    return Settings(
        _env_file=None,
        DATABASE_URL=os.getenv("ANOMALY_TEST_DATABASE_URL", ""),
        REDIS_URL="redis://127.0.0.1:16379/0",
        AUTH_ENABLED=False,
        MARKET_TRADE_RETENTION_DAYS=TRADE_DAYS,
        MARKET_BOOK_RETENTION_DAYS=BOOK_DAYS,
    )


@pytest.fixture
def db() -> Session:
    url = os.getenv("ANOMALY_TEST_DATABASE_URL")
    if not url:
        pytest.skip("设置 ANOMALY_TEST_DATABASE_URL 以执行保留清理集成测试")
    engine = create_engine(url)
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(connection, expire_on_commit=False)
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


def _trade(trade_id: int, ts: dt.datetime, qty: str, is_buy: bool) -> MarketTrade:
    price = Decimal("100")
    q = Decimal(qty)
    return MarketTrade(
        exchange="binance",
        market_type=MARKET,
        symbol=SYMBOL,
        trade_id=trade_id,
        price=price,
        quantity=q,
        quote_quantity=price * q,
        is_taker_buy=is_buy,
        exchange_ts=ts,
        received_at=ts,
    )


def _book(captured_at: dt.datetime) -> OrderbookSnapshot:
    return OrderbookSnapshot(
        exchange="binance",
        market_type=MARKET,
        symbol=SYMBOL,
        captured_at=captured_at,
        bids=[],
        asks=[],
        best_bid=Decimal("100"),
        best_ask=Decimal("101"),
        bid_qty_sum=Decimal("1"),
        ask_qty_sum=Decimal("1"),
        spread_bps=Decimal("100"),
    )


def _count(db: Session, model: type, *where: object) -> int:
    return db.scalar(select(func.count()).select_from(model).where(*where)) or 0


class TestTradeRetention:
    def test_expired_trades_are_aggregated_then_deleted(self, db: Session) -> None:
        old = AS_OF - dt.timedelta(days=TRADE_DAYS + 5)
        # 同一分钟两笔：一买一卖，验证方向与数量分别落到买/卖两侧
        db.add_all(
            [
                _trade(1, old.replace(second=10), "2", is_buy=True),
                _trade(2, old.replace(second=40), "3", is_buy=False),
            ]
        )
        db.flush()

        result = run_retention(db, as_of=AS_OF, settings=_settings(), symbols=[SYMBOL])

        feature = db.scalars(
            select(MarketTradeMinuteFeature).where(
                MarketTradeMinuteFeature.symbol == SYMBOL,
            )
        ).one()
        assert feature.trade_count == 2
        assert feature.taker_buy_quantity == Decimal("2")
        assert feature.taker_sell_quantity == Decimal("3")
        assert feature.taker_buy_quote == Decimal("200")
        assert feature.taker_sell_quote == Decimal("300")
        assert result.trades_deleted == 2
        assert _count(db, MarketTrade, MarketTrade.symbol == SYMBOL) == 0

    def test_recent_trades_are_kept_untouched(self, db: Session) -> None:
        recent = AS_OF - dt.timedelta(days=1)
        db.add(_trade(10, recent, "1", is_buy=True))
        db.flush()

        run_retention(db, as_of=AS_OF, settings=_settings(), symbols=[SYMBOL])

        assert _count(db, MarketTrade, MarketTrade.symbol == SYMBOL) == 1
        assert _count(db, MarketTradeMinuteFeature, MarketTradeMinuteFeature.symbol == SYMBOL) == 0

    def test_rerun_is_idempotent(self, db: Session) -> None:
        old = AS_OF - dt.timedelta(days=TRADE_DAYS + 5)
        db.add(_trade(20, old, "4", is_buy=True))
        db.flush()

        run_retention(db, as_of=AS_OF, settings=_settings(), symbols=[SYMBOL])
        second = run_retention(db, as_of=AS_OF, settings=_settings(), symbols=[SYMBOL])

        # 第二次没有可删的原始成交，特征表也只有一行（ON CONFLICT 覆盖，不重复）
        assert second.trades_deleted == 0
        assert _count(db, MarketTradeMinuteFeature, MarketTradeMinuteFeature.symbol == SYMBOL) == 1

    def test_derived_features_survive_raw_deletion(self, db: Session) -> None:
        # 注意：本用例只能断言「删除后特征仍在」这一终态。
        # 「先聚合后删除」的顺序由 run_retention 中两条语句的先后保证，
        # 终态测试无法区分两种顺序，故顺序本身由代码评审与 SQL 结构测试守护。
        old = AS_OF - dt.timedelta(days=TRADE_DAYS + 5)
        db.add(_trade(30, old, "1", is_buy=False))
        db.flush()

        run_retention(db, as_of=AS_OF, settings=_settings(), symbols=[SYMBOL])

        assert _count(db, MarketTradeMinuteFeature, MarketTradeMinuteFeature.symbol == SYMBOL) == 1
        assert _count(db, MarketTrade, MarketTrade.symbol == SYMBOL) == 0


class TestBookRetention:
    def test_expired_book_snapshots_are_deleted(self, db: Session) -> None:
        old = AS_OF - dt.timedelta(days=BOOK_DAYS + 2)
        db.add(_book(old))
        db.flush()

        result = run_retention(db, as_of=AS_OF, settings=_settings(), symbols=[SYMBOL])

        assert result.books_deleted == 1
        assert _count(db, OrderbookSnapshot, OrderbookSnapshot.symbol == SYMBOL) == 0

    def test_recent_book_snapshots_are_kept(self, db: Session) -> None:
        recent = AS_OF - dt.timedelta(days=BOOK_DAYS - 5)
        db.add(_book(recent))
        db.flush()

        run_retention(db, as_of=AS_OF, settings=_settings(), symbols=[SYMBOL])

        assert _count(db, OrderbookSnapshot, OrderbookSnapshot.symbol == SYMBOL) == 1

    def test_book_and_trade_use_different_retention_windows(self, db: Session) -> None:
        # 反向探针：盘口 35 天前应删（30 天保留），成交 35 天前应留（90 天保留）。
        # 若两者错用同一窗口，这两条断言必有一条失败。
        age = AS_OF - dt.timedelta(days=35)
        db.add_all([_book(age), _trade(40, age, "1", is_buy=True)])
        db.flush()

        run_retention(db, as_of=AS_OF, settings=_settings(), symbols=[SYMBOL])

        assert _count(db, OrderbookSnapshot, OrderbookSnapshot.symbol == SYMBOL) == 0
        assert _count(db, MarketTrade, MarketTrade.symbol == SYMBOL) == 1
