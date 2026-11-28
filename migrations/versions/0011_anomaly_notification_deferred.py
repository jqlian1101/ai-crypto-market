"""V0011: anomaly_events.notification_status 增加 DEFERRED（PRD 22.4.4.2）。

账户级配额超限的非 CRITICAL 事件置为 DEFERRED（待日报消费），
不再误用 SUPPRESSED（SUPPRESSED 表示去重命中，语义不同）。
"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0011_anomaly_deferred"
down_revision: str | None = "0010_analysis_runs_anomaly_link"
branch_labels: str | None = None
depends_on: str | None = None

_OLD = "notification_status IN ('PENDING','SENT','SUPPRESSED','FAILED')"
_NEW = "notification_status IN ('PENDING','SENT','SUPPRESSED','FAILED','DEFERRED')"
_CONSTRAINT = "ck_anomaly_events_notification_status"


def upgrade() -> None:
    op.drop_constraint(_CONSTRAINT, "anomaly_events", type_="check")
    op.create_check_constraint(_CONSTRAINT, "anomaly_events", _NEW)


def downgrade() -> None:
    # 降级前先把 DEFERRED 回落为 PENDING，否则旧 CHECK 会拒绝已有行。
    op.execute(
        sa.text(
            "UPDATE anomaly_events SET notification_status = 'PENDING' WHERE notification_status = 'DEFERRED'"
        )
    )
    op.drop_constraint(_CONSTRAINT, "anomaly_events", type_="check")
    op.create_check_constraint(_CONSTRAINT, "anomaly_events", _OLD)
