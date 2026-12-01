"""V0016: 渠道限流与 token 缓存表（notification_channel_state）。

PRD 第 30.6 / 22.7 节：令牌桶、企微 access_token、连续失败计数需跨进程、跨重启持久化。
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0016_notification_channel_state"
down_revision: str | None = "0015_predictions_reference_price"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "notification_channel_state",
        sa.Column("channel", sa.Text, nullable=False, primary_key=True),
        sa.Column("token_bucket", postgresql.JSONB, nullable=False),
        sa.Column("access_token", sa.Text, nullable=True),
        sa.Column("access_token_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consecutive_failures", sa.Integer, nullable=False, server_default="0"),
        sa.Column("last_error", postgresql.JSONB, nullable=True),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("health", sa.Text, nullable=False, server_default="UNKNOWN"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "health IN ('HEALTHY','DEGRADED','UNAVAILABLE','UNKNOWN')",
            name="notif_channel_state_health",
        ),
    )


def downgrade() -> None:
    op.drop_table("notification_channel_state")
