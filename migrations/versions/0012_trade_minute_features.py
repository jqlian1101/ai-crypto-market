"""V0012: 分钟级成交派生特征表 market_trade_minute_features（PRD 27.3）。

原始成交 ``market_trades`` 按 ``MARKET_TRADE_RETENTION_DAYS`` 清理前，
先把分钟桶的主动买卖量/额落入本表，保留可复用的派生数据。
"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0012_trade_minute_features"
down_revision: str | None = "0011_anomaly_deferred"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "market_trade_minute_features",
        sa.Column("exchange", sa.Text, nullable=False, server_default="binance"),
        sa.Column("market_type", sa.Text, nullable=False),
        sa.Column("symbol", sa.Text, nullable=False),
        sa.Column("minute_ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("trade_count", sa.Integer, nullable=False),
        sa.Column("taker_buy_quantity", sa.Numeric(38, 12), nullable=False),
        sa.Column("taker_sell_quantity", sa.Numeric(38, 12), nullable=False),
        sa.Column("taker_buy_quote", sa.Numeric(38, 12), nullable=False),
        sa.Column("taker_sell_quote", sa.Numeric(38, 12), nullable=False),
        sa.PrimaryKeyConstraint(
            "exchange",
            "market_type",
            "symbol",
            "minute_ts",
            name="pk_market_trade_minute_features",
        ),
        sa.CheckConstraint(
            "market_type IN ('SPOT','USDM_FUTURES')",
            name="ck_market_trade_minute_features_market_type",
        ),
    )
    op.create_index(
        "idx_trade_minute_features_window",
        "market_trade_minute_features",
        ["symbol", "market_type", sa.text("minute_ts DESC")],
    )


def downgrade() -> None:
    op.drop_index("idx_trade_minute_features_window", table_name="market_trade_minute_features")
    op.drop_table("market_trade_minute_features")
