"""Add horizon / rule_version to anomaly_evaluations

Revision ID: 0018_anomaly_eval_horizon
Revises: 0017_notification_templates
Create Date: 2026-12-11 09:40:00.000000

异动后表现评估口径：
- ``horizon``：1h / 4h 各自独立成行，不同窗口长度的方向命中不可混合汇总；
- ``rule_version``：规则阈值版本，同一 rule_id 的不同版本分开统计；
- 唯一约束 ``uq_anomaly_eval_group_window``：(rule, version, symbol,
  market, horizon, window) 上的去重约束，与确定性主键互为兜底。

历史行为兼容：两列均可为空（旧行保持 NULL，不参与按 horizon 的排名）。
唯一约束对含 NULL 的行不生效（PostgreSQL 默认 NULLS DISTINCT），
因此不会与历史数据冲突。
"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0018_anomaly_eval_horizon"
down_revision: str | None = "0017_notification_templates"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column(
        "anomaly_evaluations",
        sa.Column("horizon", sa.Text(), nullable=True),
    )
    op.add_column(
        "anomaly_evaluations",
        sa.Column("rule_version", sa.Text(), nullable=True),
    )
    op.create_unique_constraint(
        "uq_anomaly_eval_group_window",
        "anomaly_evaluations",
        [
            "rule_id",
            "rule_version",
            "symbol",
            "market_type",
            "horizon",
            "window_start",
            "window_end",
        ],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_anomaly_eval_group_window",
        "anomaly_evaluations",
        type_="unique",
    )
    op.drop_column("anomaly_evaluations", "rule_version")
    op.drop_column("anomaly_evaluations", "horizon")
