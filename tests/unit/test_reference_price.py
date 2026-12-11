"""共享基准价取价口径的单元测试（PRD 33.2）。"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from aicrypto.services.reference_price import ReferencePrice, get_reference_price

PUBLISHED = dt.datetime(2026, 12, 1, 12, 0, 0)


class _FakeResult:
    def __init__(self, trade: object | None) -> None:
        self._trade = trade

    def scalar_one_or_none(self) -> object | None:
        return self._trade


class _FakeSession:
    def __init__(self, trade: object | None) -> None:
        self._trade = trade
        self.statements: list[object] = []

    def execute(self, stmt: object) -> _FakeResult:
        self.statements.append(stmt)
        return _FakeResult(self._trade)


class _Trade:
    def __init__(self) -> None:
        self.price = Decimal("42000.50")
        self.received_at = PUBLISHED - dt.timedelta(seconds=2)
        self.exchange_ts = PUBLISHED - dt.timedelta(seconds=3)


def _compiled_sql() -> str:
    session = _FakeSession(None)
    get_reference_price(
        session,  # type: ignore[arg-type]
        symbol="BTC/USDT",
        market_type="SPOT",
        published_at=PUBLISHED,
    )
    return str(session.statements[0].compile(compile_kwargs={"literal_binds": True}))  # type: ignore[attr-defined]


def test_returns_none_without_trade() -> None:
    assert (
        get_reference_price(
            _FakeSession(None),  # type: ignore[arg-type]
            symbol="BTC/USDT",
            market_type="SPOT",
            published_at=PUBLISHED,
        )
        is None
    )


def test_returns_trade_price_and_received_at() -> None:
    # ``at`` 的口径是本地接收时刻 received_at，而不是 exchange_ts
    base = get_reference_price(
        _FakeSession(_Trade()),  # type: ignore[arg-type]
        symbol="BTC/USDT",
        market_type="SPOT",
        published_at=PUBLISHED,
    )
    assert base == ReferencePrice(
        price=Decimal("42000.50"),
        at=PUBLISHED - dt.timedelta(seconds=2),
        source="market_trades",
    )


def test_sql_bounds_received_at_to_five_second_window() -> None:
    sql = _compiled_sql()
    assert "market_trades.received_at <= " in sql
    assert "market_trades.received_at >= " in sql
    assert "2026-12-01 11:59:55" in sql  # window_start = published_at - 5s
    assert "2026-12-01 12:00:00" in sql  # 不得晚于 published_at


def test_sql_bounds_exchange_ts_to_same_window() -> None:
    # PRD 33.2：交易所时间与本地接收时间均不得晚于 published_at，
    # 且迟到入库的旧成交（exchange_ts 早于窗口）也必须被排除
    sql = _compiled_sql()
    assert "market_trades.exchange_ts <= " in sql
    assert "market_trades.exchange_ts >= " in sql


def test_sql_rejects_non_positive_price() -> None:
    assert "market_trades.price > " in _compiled_sql()
