"""V0017: 消息模板版本表（notification_templates）。

PRD 第 30.6 / 22.7 节：同一语义结构按 channel 分别渲染，主键 (template_key, channel, version)。
"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0017_notification_templates"
down_revision: str | None = "0016_notification_channel_state"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "notification_templates",
        sa.Column("template_key", sa.Text, nullable=False),
        sa.Column("channel", sa.Text, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint(
            "template_key", "channel", "version", name="pk_notif_templates"
        ),
        sa.CheckConstraint(
            "channel IN ('feishu','wecom_app','wecom_bot')",
            name="notif_templates_channel",
        ),
        sa.CheckConstraint("version >= 1", name="notif_templates_version"),
        sa.CheckConstraint("length(body) > 0", name="notif_templates_body"),
    )


def downgrade() -> None:
    op.drop_table("notification_templates")
