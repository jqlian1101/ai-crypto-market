"""数据保留清理的纯逻辑测试（PRD 27.3 / 27.4，L-03 / L-04）。"""

from __future__ import annotations

import datetime as dt

from aicrypto.services.retention import (
    aggregate_trades_to_minutes_sql,
    book_cutoff,
    trade_cutoff,
)

AS_OF = dt.datetime(2026, 11, 28, 12, 0, tzinfo=dt.UTC)


class TestCutoffs:
    def test_trade_cutoff_is_retention_days_before_as_of(self) -> None:
        assert trade_cutoff(as_of=AS_OF, retention_days=90) == AS_OF - dt.timedelta(days=90)

    def test_book_cutoff_is_retention_days_before_as_of(self) -> None:
        assert book_cutoff(as_of=AS_OF, retention_days=30) == AS_OF - dt.timedelta(days=30)

    def test_trade_and_book_cutoffs_are_independent(self) -> None:
        # 反向探针：两类保留期不能互相串用（否则盘口会按成交的 90 天保留）
        assert trade_cutoff(as_of=AS_OF, retention_days=90) != book_cutoff(
            as_of=AS_OF, retention_days=30
        )


class TestAggregateSql:
    def test_aggregates_before_cutoff_only(self) -> None:
        sql = aggregate_trades_to_minutes_sql()
        assert "WHERE exchange_ts < :cutoff" in sql

    def test_direction_taken_from_is_taker_buy_not_recomputed(self) -> None:
        # 买卖方向必须直接用入库时已转换好的 is_taker_buy（30.2），不得在此重算
        sql = aggregate_trades_to_minutes_sql()
        assert "FILTER (WHERE is_taker_buy)" in sql
        assert "FILTER (WHERE NOT is_taker_buy)" in sql
        assert "isBuyerMaker" not in sql

    def test_upsert_makes_aggregation_idempotent(self) -> None:
        # 幂等纪律：同一分钟桶重复聚合必须覆盖而非报唯一约束错误
        sql = aggregate_trades_to_minutes_sql()
        assert "ON CONFLICT (exchange, market_type, symbol, minute_ts) DO UPDATE" in sql

    def test_minute_bucket_is_truncated_to_minute(self) -> None:
        sql = aggregate_trades_to_minutes_sql()
        assert "date_trunc('minute', exchange_ts)" in sql

    def test_symbol_clause_is_appended_when_given(self) -> None:
        sql = aggregate_trades_to_minutes_sql(symbol_clause=" AND symbol = ANY(:symbols)")
        assert "AND symbol = ANY(:symbols)" in sql
