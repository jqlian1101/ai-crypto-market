"""数据保留与清理（PRD 27.3 / 27.4 / 37.8，L-03 / L-04）。

**保留策略**

- ``market_trades``：超过 ``MARKET_TRADE_RETENTION_DAYS`` 的原始成交删除，
  但**删除前**先把分钟桶聚合写入 ``market_trade_minute_features``
  （PRD 27.3「90 天之后只留聚合特征」）。
- ``orderbook_snapshots``：超过 ``MARKET_BOOK_RETENTION_DAYS`` 直接删除
  （原始深度不长期保留，PRD 27.3）。

**设计纪律**

1. **先落派生特征，后删原始数据**：两步在同一事务内完成，
   任一步失败整体回滚，绝不出现「原始已删、特征未写」。
2. **幂等**：聚合用 ``ON CONFLICT DO UPDATE`` 覆盖同一分钟桶；
   删除按时间条件，重复执行结果不变。因此补跑清理是安全的
   （PRD 37.8 / 23.1.3）。
3. **截止时间按 UTC 计算**，与全库一致（30.1）。
4. **只删已过保留期的数据**：截止点是 ``now - retention``，
   不会触碰在用窗口（最长读取窗口 2h，远小于保留期）。
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session

from aicrypto.common.clock import now
from aicrypto.config.settings import Settings, get_settings


@dataclass(frozen=True)
class RetentionResult:
    """一次清理的统计（用于日志与 job_runs.result）。"""

    trades_aggregated_minutes: int
    trades_deleted: int
    books_deleted: int
    trade_cutoff: dt.datetime
    book_cutoff: dt.datetime


def trade_cutoff(*, as_of: dt.datetime, retention_days: int) -> dt.datetime:
    """成交的清理截止点：早于该时刻的原始成交需要先聚合再删除。"""
    return as_of - dt.timedelta(days=retention_days)


def book_cutoff(*, as_of: dt.datetime, retention_days: int) -> dt.datetime:
    """盘口的清理截止点：早于该时刻的快照直接删除。"""
    return as_of - dt.timedelta(days=retention_days)


def _symbol_clause(symbols: Sequence[str] | None) -> tuple[str, dict[str, object]]:
    """可选的符号过滤。生产调用不传（清理全部）；测试限定到测试符号，避免误删共享库数据。"""
    if not symbols:
        return "", {}
    return " AND symbol = ANY(:symbols)", {"symbols": list(symbols)}


def aggregate_trades_to_minutes_sql(*, symbol_clause: str = "") -> str:
    """把 ``market_trades`` 的分钟桶聚合并 upsert 到特征表。

    买卖方向取 ``is_taker_buy``（已在入库时按 30.2 转换），不在此重算。
    """
    return f"""
        INSERT INTO market_trade_minute_features (
            exchange, market_type, symbol, minute_ts, trade_count,
            taker_buy_quantity, taker_sell_quantity,
            taker_buy_quote, taker_sell_quote
        )
        SELECT
            exchange,
            market_type,
            symbol,
            date_trunc('minute', exchange_ts) AS minute_ts,
            COUNT(*) AS trade_count,
            COALESCE(SUM(quantity) FILTER (WHERE is_taker_buy), 0) AS taker_buy_quantity,
            COALESCE(SUM(quantity) FILTER (WHERE NOT is_taker_buy), 0) AS taker_sell_quantity,
            COALESCE(SUM(quote_quantity) FILTER (WHERE is_taker_buy), 0) AS taker_buy_quote,
            COALESCE(SUM(quote_quantity) FILTER (WHERE NOT is_taker_buy), 0) AS taker_sell_quote
        FROM market_trades
        WHERE exchange_ts < :cutoff{symbol_clause}
        GROUP BY exchange, market_type, symbol, date_trunc('minute', exchange_ts)
        ON CONFLICT (exchange, market_type, symbol, minute_ts) DO UPDATE SET
            trade_count = EXCLUDED.trade_count,
            taker_buy_quantity = EXCLUDED.taker_buy_quantity,
            taker_sell_quantity = EXCLUDED.taker_sell_quantity,
            taker_buy_quote = EXCLUDED.taker_buy_quote,
            taker_sell_quote = EXCLUDED.taker_sell_quote
    """


def run_retention(
    db: Session,
    *,
    as_of: dt.datetime | None = None,
    settings: Settings | None = None,
    symbols: Sequence[str] | None = None,
) -> RetentionResult:
    """执行一次保留清理。调用方负责事务边界（应在单个 session_scope 内调用）。

    :param symbols: 仅清理指定符号（测试用）。生产不传，清理全部。
    """
    cfg: Settings = settings or get_settings()
    as_of = as_of or now()

    t_cutoff = trade_cutoff(as_of=as_of, retention_days=cfg.MARKET_TRADE_RETENTION_DAYS)
    b_cutoff = book_cutoff(as_of=as_of, retention_days=cfg.MARKET_BOOK_RETENTION_DAYS)
    sym_sql, sym_params = _symbol_clause(symbols)

    # 统计一律用 RETURNING 的行数，而非 cursor.rowcount（见 test_ingest_rowcount_guard，PRD 29.7）。

    # 1. 先聚合落库（派生特征）
    aggregated = len(
        db.execute(
            text(aggregate_trades_to_minutes_sql(symbol_clause=sym_sql) + " RETURNING 1"),
            {"cutoff": t_cutoff, **sym_params},
        ).all()
    )

    # 2. 再删原始成交（同一事务：聚合失败则不会删）
    trades_deleted = len(
        db.execute(
            text(f"DELETE FROM market_trades WHERE exchange_ts < :cutoff{sym_sql} RETURNING 1"),
            {"cutoff": t_cutoff, **sym_params},
        ).all()
    )

    # 3. 盘口快照直接按保留期删除
    books_deleted = len(
        db.execute(
            text(
                f"DELETE FROM orderbook_snapshots WHERE captured_at < :cutoff{sym_sql} RETURNING 1"
            ),
            {"cutoff": b_cutoff, **sym_params},
        ).all()
    )

    return RetentionResult(
        trades_aggregated_minutes=aggregated,
        trades_deleted=trades_deleted,
        books_deleted=books_deleted,
        trade_cutoff=t_cutoff,
        book_cutoff=b_cutoff,
    )


__all__ = [
    "RetentionResult",
    "aggregate_trades_to_minutes_sql",
    "book_cutoff",
    "run_retention",
    "trade_cutoff",
]
