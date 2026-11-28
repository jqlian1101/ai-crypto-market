"""V0014: 预测评估结果表（prediction_evaluations）。

PRD 第 30.9.4 节：存储 EvaluationAggregator 的输出。
"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0014_prediction_evaluations"
down_revision: str | None = "0013_evaluation_tables"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "prediction_evaluations",
        sa.Column("evaluation_id", sa.Text, nullable=False, primary_key=True),
        sa.Column(
            "prediction_id",
            sa.Text,
            sa.ForeignKey("predictions.prediction_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
        # 方向评估
        sa.Column("direction_actual_label", sa.Text, nullable=True),
        sa.Column("direction_predicted", sa.Text, nullable=True),
        sa.Column("direction_is_correct", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("return_pct", sa.Numeric(10, 4), nullable=True),
        # Brier Score
        sa.Column("brier_score", sa.Numeric(5, 4), nullable=True),
        sa.Column("brier_is_valid", sa.Boolean, nullable=False, server_default="false"),
        # 区间覆盖
        sa.Column("interval_is_hit", sa.Boolean, nullable=True),
        sa.Column("interval_width_pct", sa.Numeric(10, 4), nullable=True),
        # MFE/MAE
        sa.Column("mfe_pct", sa.Numeric(10, 4), nullable=True),
        sa.Column("mae_pct", sa.Numeric(10, 4), nullable=True),
        # 价格误差
        sa.Column("price_error_mae", sa.Numeric(20, 8), nullable=True),
        sa.Column("price_error_mape", sa.Numeric(10, 4), nullable=True),
        # 有效性
        sa.Column("is_valid", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("skip_reason", sa.Text, nullable=True),
        # 元数据
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        # 约束
        sa.CheckConstraint(
            "direction_actual_label IS NULL OR direction_actual_label IN ('UP','DOWN','FLAT')",
            name="ck_pred_eval_actual_label",
        ),
        sa.CheckConstraint(
            "direction_predicted IS NULL OR direction_predicted IN ('LONG','SHORT','NEUTRAL')",
            name="ck_pred_eval_predicted",
        ),
    )
    
    # 索引
    op.create_index("idx_pred_eval_prediction", "prediction_evaluations", ["prediction_id"])
    op.create_index("idx_pred_eval_evaluated_at", "prediction_evaluations", ["evaluated_at"])


def downgrade() -> None:
    op.drop_table("prediction_evaluations")
