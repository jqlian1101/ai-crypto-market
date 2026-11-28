"""Create signals, predictions, anomaly_evaluations tables

Revision ID: 0013
Revises: 0012_trade_minute_features
Create Date: 2026-11-28 22:50:00.000000

P7 评估表：信号注册、预测追踪、异动规则评估
"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "0013_evaluation_tables"
down_revision = "0012_trade_minute_features"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 创建 signals 表
    op.create_table(
        "signals",
        sa.Column("signal_id", sa.Text(), nullable=False),
        sa.Column("snapshot_id", sa.Text(), nullable=False),
        sa.Column("rule_id", sa.Text(), nullable=False),
        sa.Column("published_at", sa.DateTime(), nullable=False),
        sa.Column("signal_window_start", sa.DateTime(), nullable=False),
        sa.Column("signal_window_end", sa.DateTime(), nullable=False),
        sa.Column("prediction_window_start", sa.DateTime(), nullable=False),
        sa.Column("prediction_window_end", sa.DateTime(), nullable=False),
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("market_type", sa.Text(), nullable=False),
        sa.Column("reference_price", sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column("reference_price_at", sa.DateTime(), nullable=False),
        sa.Column("reference_price_source", sa.Text(), nullable=True),
        sa.Column("direction", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column(
            "scenario_probabilities",
            sa.JSON(),
            nullable=True,
            comment="Probabilities for UP/DOWN/FLAT scenarios",
        ),
        sa.Column("price_target", sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column(
            "price_interval_lower", sa.Numeric(precision=20, scale=8), nullable=True
        ),
        sa.Column(
            "price_interval_upper", sa.Numeric(precision=20, scale=8), nullable=True
        ),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "market_type IN ('SPOT','USDM_FUTURES')",
            name="ck_signals_market_type",
        ),
        sa.CheckConstraint(
            "direction IN ('UP','DOWN','FLAT','NEUTRAL')",
            name="ck_signals_direction",
        ),
        sa.CheckConstraint(
            "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)",
            name="ck_signals_confidence_range",
        ),
        sa.PrimaryKeyConstraint("signal_id", name="pk_signals"),
    )
    op.create_index("idx_signals_symbol_published", "signals", ["symbol", "published_at"])
    op.create_index("idx_signals_rule_window", "signals", ["rule_id", "signal_window_end"])
    op.create_index("idx_signals_snapshot_id", "signals", ["snapshot_id"])

    # 创建 predictions 表
    op.create_table(
        "predictions",
        sa.Column("prediction_id", sa.Text(), nullable=False),
        sa.Column("analysis_run_id", sa.Text(), nullable=False),
        sa.Column("signal_ids", sa.JSON(), nullable=True),
        sa.Column("published_at", sa.DateTime(), nullable=False),
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("market_type", sa.Text(), nullable=False),
        sa.Column("prediction_window_start", sa.DateTime(), nullable=False),
        sa.Column("prediction_window_end", sa.DateTime(), nullable=False),
        sa.Column("direction", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("probability_up", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("probability_down", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("probability_flat", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("price_target", sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column(
            "price_interval_lower", sa.Numeric(precision=20, scale=8), nullable=True
        ),
        sa.Column(
            "price_interval_upper", sa.Numeric(precision=20, scale=8), nullable=True
        ),
        sa.Column("expiry_at", sa.DateTime(), nullable=False),
        sa.Column("is_expired", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "evaluation_status",
            sa.Text(),
            server_default=sa.text("'PENDING'"),
            nullable=False,
        ),
        sa.Column("evaluation_skip_reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["analysis_run_id"],
            ["analysis_runs.run_id"],
            name="fk_predictions_analysis_run",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "direction IN ('UP','DOWN','NEUTRAL')",
            name="ck_predictions_direction",
        ),
        sa.CheckConstraint(
            "evaluation_status IN ('PENDING','EVALUATING','COMPLETED','FAILED','SKIPPED')",
            name="ck_predictions_eval_status",
        ),
        sa.PrimaryKeyConstraint("prediction_id", name="pk_predictions"),
    )
    op.create_index("idx_predictions_symbol_expiry", "predictions", ["symbol", "expiry_at"])
    op.create_index("idx_predictions_analysis_run", "predictions", ["analysis_run_id"])
    op.create_index("idx_predictions_expired", "predictions", ["is_expired", "expiry_at"])

    # 创建 anomaly_evaluations 表
    op.create_table(
        "anomaly_evaluations",
        sa.Column("evaluation_id", sa.Text(), nullable=False),
        sa.Column("rule_id", sa.Text(), nullable=False),
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("market_type", sa.Text(), nullable=False),
        sa.Column("window_start", sa.DateTime(), nullable=False),
        sa.Column("window_end", sa.DateTime(), nullable=False),
        sa.Column("triggered_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("correct_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("skipped_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("accuracy", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("sample_size", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "is_insufficient_sample",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("confidence_level", sa.Text(), nullable=True),
        sa.Column(
            "evaluator_version",
            sa.Text(),
            server_default=sa.text("'v1.0.0'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "market_type IN ('SPOT','USDM_FUTURES')",
            name="ck_anomaly_eval_market_type",
        ),
        sa.CheckConstraint(
            "confidence_level IS NULL OR confidence_level IN ('INSUFFICIENT','LOW_CONFIDENCE','SUFFICIENT')",
            name="ck_anomaly_eval_confidence",
        ),
        sa.PrimaryKeyConstraint("evaluation_id", name="pk_anomaly_evaluations"),
    )
    op.create_index(
        "idx_anomaly_eval_rule_symbol_window",
        "anomaly_evaluations",
        ["rule_id", "symbol", "window_start"],
    )
    op.create_index("idx_anomaly_eval_window", "anomaly_evaluations", ["window_start", "window_end"])


def downgrade() -> None:
    op.drop_index("idx_anomaly_eval_window", table_name="anomaly_evaluations")
    op.drop_index("idx_anomaly_eval_rule_symbol_window", table_name="anomaly_evaluations")
    op.drop_table("anomaly_evaluations")

    op.drop_index("idx_predictions_expired", table_name="predictions")
    op.drop_index("idx_predictions_analysis_run", table_name="predictions")
    op.drop_index("idx_predictions_symbol_expiry", table_name="predictions")
    op.drop_table("predictions")

    op.drop_index("idx_signals_snapshot_id", table_name="signals")
    op.drop_index("idx_signals_rule_window", table_name="signals")
    op.drop_index("idx_signals_symbol_published", table_name="signals")
    op.drop_table("signals")
