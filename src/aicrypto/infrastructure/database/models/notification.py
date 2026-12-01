"""通知推送表模型（PRD 第 30.7 节）。"""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import ForeignKeyConstraint, Integer, Text, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from aicrypto.infrastructure.database.base import (
    Base,
    bool_column,
    ck,
    desc_idx,
    idx,
    json_column,
    pk,
)

NOTIFICATION_EVENT_TYPES = ("ANOMALY", "SCHEDULED_REPORT", "SYSTEM_ALERT")
NOTIFICATION_CHANNELS = ("feishu", "wecom_app", "wecom_bot")
NOTIFICATION_RENDERED_TYPES = ("interactive", "text", "markdown", "template_card")
NOTIFICATION_DELIVERY_STATUSES = (
    "SUCCESS",
    "PARTIAL",
    "FAILED",
    "RATE_LIMITED",
    "SKIPPED",
    "PENDING",
)
NOTIFICATION_DELIVERY_MODES = ("broadcast", "first_success", "severity_routing")
NOTIFICATION_SEVERITIES = ("INFO", "WARN", "CRITICAL")


class NotificationEvent(Base):
    """推送投递记录（PRD 22.4.4 / 30.7）。

    一条异动事件可产生多条投递记录，每条对应一个 (channel, revision)。
    同一 (fingerprint, revision) 在 TTL 内只能成功投递一次（PRD 22.4.4.1）。
    """

    __tablename__ = "notification_events"
    notification_event_id: Mapped[str] = mapped_column(Text, nullable=False, primary_key=True)
    created_at: Mapped[dt.datetime] = mapped_column(nullable=False)
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(Text, nullable=False)
    push_mode: Mapped[str] = mapped_column(Text, nullable=False)
    fingerprint: Mapped[str | None] = mapped_column(Text, nullable=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    revision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    channel: Mapped[str] = mapped_column(Text, nullable=False)
    rendered_type: Mapped[str] = mapped_column(Text, nullable=False)
    recipient_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload_digest: Mapped[str] = mapped_column(Text, nullable=False)
    payload_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    delivery_status: Mapped[str] = mapped_column(
        Text, nullable=False, default="PENDING", server_default="PENDING"
    )
    response_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    response_body: Mapped[Any] = json_column(nullable=True)
    invalid_recipients: Mapped[list[str] | None] = mapped_column(ARRAY(Text), nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_test: Mapped[bool] = bool_column(default=False)
    is_backfill: Mapped[bool] = bool_column(default=False)
    error: Mapped[Any] = json_column(nullable=True)
    anomaly_event_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    signal_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    job_run_id: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        pk("pk_notif_events", "notification_event_id"),
        ck("notif_events_severity", "severity IN ('INFO','WARN','CRITICAL')"),
        ck(
            "notif_events_status",
            "delivery_status IN ('SUCCESS','PARTIAL','FAILED','RATE_LIMITED','SKIPPED','PENDING')",
        ),
        ForeignKeyConstraint(
            ["anomaly_event_id"],
            ["anomaly_events.anomaly_event_id"],
            name="fk_notif_events_anomaly",
            ondelete="SET NULL",
        ),
        desc_idx("idx_notification_events_created", "created_at"),
        desc_idx("idx_notification_events_status", "delivery_status", "created_at"),
        idx("idx_notification_events_fingerprint", "fingerprint", "revision"),
    )


class NotificationDeadLetter(Base):
    """死信队列（PRD 22.4.3 / 30.7）。

    重试耗尽后的消息进入死信队列，可手动重发。
    """

    __tablename__ = "notification_dead_letters"
    dead_letter_id: Mapped[str] = mapped_column(Text, nullable=False, primary_key=True)
    notification_event_id: Mapped[str] = mapped_column(Text, nullable=False)
    channel: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    payload_ref: Mapped[str] = mapped_column(Text, nullable=False)
    retryable: Mapped[bool] = bool_column(default=False)
    created_at: Mapped[dt.datetime] = mapped_column(nullable=False)
    resolved_at: Mapped[dt.datetime | None] = mapped_column(nullable=True)
    resolution: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        pk("pk_dead_letter", "dead_letter_id"),
        ForeignKeyConstraint(
            ["notification_event_id"],
            ["notification_events.notification_event_id"],
            name="fk_dead_letter_event",
            ondelete="CASCADE",
        ),
        desc_idx("idx_notification_dead_letters_created", "created_at"),
        idx("idx_notification_dead_letters_event", "notification_event_id"),
    )


class NotificationPreferences(Base):
    """用户推送偏好（PRD 22.4.4.2 / 30.7）。

    单行表（id='default'），存储全局推送配置。
    """

    __tablename__ = "notification_preferences"
    id: Mapped[str] = mapped_column(Text, nullable=False, primary_key=True)
    daily_quota: Mapped[int] = mapped_column(
        Integer, nullable=False, default=60, server_default="60"
    )
    quiet_hours: Mapped[str] = mapped_column(
        Text, nullable=False, default="00:00-07:00", server_default="00:00-07:00"
    )
    critical_bypass_quiet: Mapped[bool] = bool_column(default=False)
    channel_enabled: Mapped[dict[str, bool]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{\"feishu\": true}'::jsonb")
    )
    delivery_mode: Mapped[str] = mapped_column(
        Text, nullable=False, default="broadcast", server_default="broadcast"
    )
    rules: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[dt.datetime] = mapped_column(nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(nullable=False)

    __table_args__ = (
        pk("pk_notif_prefs", "id"),
        ck("notif_prefs_mode", "delivery_mode IN ('broadcast','first_success','severity_routing')"),
    )


NOTIFICATION_CHANNEL_HEALTH = ("HEALTHY", "DEGRADED", "UNAVAILABLE", "UNKNOWN")


class NotificationTemplate(Base):
    """消息模板版本（PRD 30.6 / 22.7）。

    同一语义结构按渠道分别渲染，因此主键包含 channel。
    version 从 1 递增；取最新版本即取 max(version)。第一步只存模板文本，
    渲染（Jinja2）与投递不在本表职责内。
    """

    __tablename__ = "notification_templates"
    template_key: Mapped[str] = mapped_column(Text, nullable=False, primary_key=True)
    channel: Mapped[str] = mapped_column(Text, nullable=False, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, primary_key=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(nullable=False)

    __table_args__ = (
        pk("pk_notif_templates", "template_key", "channel", "version"),
        ck(
            "notif_templates_channel",
            "channel IN (" + ",".join(f"'{c}'" for c in NOTIFICATION_CHANNELS) + ")",
        ),
        ck("notif_templates_version", "version >= 1"),
        ck("notif_templates_body", "length(body) > 0"),
    )


class NotificationChannelState(Base):
    """各渠道的限流状态与 token 缓存（PRD 30.6 / 22.7）。

    一行一个渠道（主键 channel）。必须持久化：
    - 令牌桶跨重启保留，否则重启会瞬时打爆渠道限流；
    - 企微 access_token 跨 worker 共享，避免重复 gettoken 触发频率限制。
    """

    __tablename__ = "notification_channel_state"
    channel: Mapped[str] = mapped_column(Text, nullable=False, primary_key=True)
    token_bucket: Mapped[dict[str, Any]] = json_column(nullable=False)
    access_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    access_token_expires_at: Mapped[dt.datetime | None] = mapped_column(nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    last_error: Mapped[Any] = json_column(nullable=True)
    last_success_at: Mapped[dt.datetime | None] = mapped_column(nullable=True)
    health: Mapped[str] = mapped_column(
        Text, nullable=False, default="UNKNOWN", server_default="UNKNOWN"
    )
    updated_at: Mapped[dt.datetime] = mapped_column(nullable=False)

    __table_args__ = (
        pk("pk_notif_channel_state", "channel"),
        ck(
            "notif_channel_state_health",
            "health IN ('HEALTHY','DEGRADED','UNAVAILABLE','UNKNOWN')",
        ),
    )


__all__ = [
    "NOTIFICATION_CHANNELS",
    "NOTIFICATION_CHANNEL_HEALTH",
    "NOTIFICATION_DELIVERY_MODES",
    "NOTIFICATION_DELIVERY_STATUSES",
    "NOTIFICATION_EVENT_TYPES",
    "NOTIFICATION_RENDERED_TYPES",
    "NOTIFICATION_SEVERITIES",
    "NotificationChannelState",
    "NotificationDeadLetter",
    "NotificationEvent",
    "NotificationPreferences",
    "NotificationTemplate",
]
