"""V0015: 在 predictions 表中添加基准价字段。

PR D 33.2：基准价 P0 需要冻结，用于评估。
"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0015_predictions_reference_price"
down_revision: str | None = "0014_prediction_evaluations"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column(
        "predictions",
        sa.Column("reference_price", sa.Numeric(20, 8), nullable=True),
    )
    op.add_column(
        "predictions",
        sa.Column("reference_price_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("predictions", "reference_price_at")
    op.drop_column("predictions", "reference_price")
