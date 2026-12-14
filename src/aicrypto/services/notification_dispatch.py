"""异动事件自动投递（PRD 22.4.4 / 22.4.4.1）。

流程：读取 ``notification_status = 'PENDING'`` 的异动事件 → 逐条投递 → 按结果更新状态。

约束：

- 投递成功后才写去重键与冷却键（``mark_delivered``）；失败不写，保证可重试；
- 状态映射：成功 → ``SENT``；去重/渠道关闭/路由无目标 → ``SUPPRESSED``；
  配额耗尽 → ``DEFERRED``；重试耗尽或不可重试 → ``FAILED``；
- 单条失败不影响同批其余事件；每条独立提交，避免一条异常回滚整批；
- ``notification_preferences`` 的 ``daily_quota`` / ``channel_enabled`` / ``delivery_mode``
  优先于 ``Settings`` 中的同名默认值（PRD 22.4.4.2）。

**单渠道说明**：当前只实现飞书一个渠道。``broadcast`` 与 ``first_success``
在单渠道下行为相同（都只发一条飞书消息）；``severity_routing`` 只能路由到飞书，
路由到未实现渠道（如 ``wecom_app``）时该事件被抑制而不是静默改发飞书。
"""

from __future__ import annotations

import datetime as dt
import logging

from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.orm import Session

from aicrypto.common.clock import now
from aicrypto.config.settings import Settings
from aicrypto.infrastructure.anomaly_state import mark_delivered
from aicrypto.infrastructure.database.models.anomaly import AnomalyEvent
from aicrypto.infrastructure.database.models.notification import NotificationPreferences
from aicrypto.infrastructure.notifications import feishu
from aicrypto.infrastructure.notifications.service import deliver_anomaly
from aicrypto.infrastructure.quota_state import try_charge

logger = logging.getLogger(__name__)

PENDING_BATCH_LIMIT = 50
_PREFERENCES_ID = "default"

#: 已实现的渠道。当前只有飞书；其余渠道名是合法配置值，但投递侧不支持。
SUPPORTED_CHANNELS = frozenset({feishu.CHANNEL})


class DeliveryPlan:
    """一次投递计划的渠道决策结果。

    ``targets`` 为空表示没有可用渠道（应抑制），``reason`` 说明原因。
    """

    def __init__(self, targets: list[str], reason: str) -> None:
        self.targets = targets
        self.reason = reason


def plan_delivery(
    *,
    severity: str,
    channel_enabled: dict[str, bool],
    delivery_mode: str,
    channel_priority: list[str] | None = None,
    severity_routing: dict[str, list[str]] | None = None,
) -> DeliveryPlan:
    """按 ``delivery_mode`` 与 ``channel_enabled`` 产出渠道计划（PRD 22.4.4）。

    只返回**已实现且启用**的渠道。未实现的渠道即使被配置为启用也不会返回，
    由原因字段说明，而不是静默降级到飞书。
    """
    enabled = [c for c, on in channel_enabled.items() if on]
    if not enabled:
        return DeliveryPlan([], "CHANNEL_DISABLED")

    if delivery_mode == "severity_routing":
        routed = list((severity_routing or {}).get(severity, []))
        targets = [c for c in routed if c in enabled and c in SUPPORTED_CHANNELS]
        if not targets:
            # 路由目标未启用或未实现：抑制，绝不改发其它渠道（否则就是把
            # 「只在手机上被吵醒」悄悄变成另一端的消息）。
            return DeliveryPlan([], "ROUTING_NO_TARGET")
        return DeliveryPlan(targets, "OK")

    if delivery_mode == "first_success":
        ordered = [c for c in (channel_priority or []) if c in enabled]
        ordered += [c for c in enabled if c not in ordered]
        for channel in ordered:
            if channel in SUPPORTED_CHANNELS:
                return DeliveryPlan([channel], "OK")
        return DeliveryPlan([], "CHANNEL_UNSUPPORTED")

    # broadcast（默认）：所有启用且已实现的渠道。
    targets = [c for c in enabled if c in SUPPORTED_CHANNELS]
    if not targets:
        return DeliveryPlan([], "CHANNEL_UNSUPPORTED")
    return DeliveryPlan(targets, "OK")


def _parse_quiet_hours(value: str) -> tuple[dt.time, dt.time] | None:
    try:
        start_raw, end_raw = value.split("-", 1)
        start = dt.time.fromisoformat(start_raw)
        end = dt.time.fromisoformat(end_raw)
    except (TypeError, ValueError):
        return None
    return start, end


def _in_quiet_hours(value: str, moment: dt.datetime, *, tz: dt.tzinfo = dt.UTC) -> bool:
    """``moment`` 是否落在免打扰窗口 ``value`` 内。

    ``value`` 是用户本地时间的 ``HH:MM-HH:MM``，因此必须先把 ``moment``
    换算到用户时区 ``tz`` 再比较（PRD 22.4.4.2 v2.3：``NOTIFY_QUIET_HOURS``
    按 ``APP_TIMEZONE`` 解释，与按 UTC 日重置的配额相互独立）。
    无时区的 ``moment`` 按 UTC 解释，与 ``common.clock`` 的口径一致。
    """
    parsed = _parse_quiet_hours(value)
    if parsed is None:
        return False
    start, end = parsed
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=dt.UTC)
    current = moment.astimezone(tz).timetz().replace(tzinfo=None)
    if start == end:
        return True
    if start < end:
        return start <= current < end
    return current >= start or current < end


async def deliver_pending_anomalies(
    db: Session,
    redis: Redis,
    *,
    settings: Settings,
    limit: int = PENDING_BATCH_LIMIT,
) -> dict[str, int]:
    """投递一批 PENDING 异动事件，返回各结果计数。"""
    rows = list(
        db.scalars(
            select(AnomalyEvent)
            .where(AnomalyEvent.notification_status.in_(("PENDING", "DEFERRED")))
            .order_by(AnomalyEvent.detected_at.asc(), AnomalyEvent.anomaly_event_id.asc())
            .limit(limit)
        )
    )
    preferences = (
        db.get(NotificationPreferences, _PREFERENCES_ID)
        if hasattr(db, "get")
        else None
    )
    quiet_hours = (
        preferences.quiet_hours
        if preferences
        else getattr(settings, "NOTIFY_QUIET_HOURS", "00:00-07:00")
    )
    critical_bypass = (
        preferences.critical_bypass_quiet
        if preferences is not None
        else getattr(settings, "NOTIFY_CRITICAL_BYPASS_QUIET", False)
    )
    # 偏好表的 daily_quota 必须优先于 settings：用户在 Dashboard 改额度，
    # 若仍读 settings 则修改永远不生效。表未初始化时才回落到配置默认值。
    daily_quota = (
        preferences.daily_quota
        if preferences is not None
        else settings.NOTIFY_DAILY_QUOTA
    )
    channel_enabled = (
        dict(preferences.channel_enabled)
        if preferences is not None
        else {feishu.CHANNEL: True}
    )
    delivery_mode = (
        preferences.delivery_mode
        if preferences is not None
        else str(getattr(settings, "NOTIFY_DELIVERY_MODE", "broadcast"))
    )
    severity_routing = getattr(settings, "severity_routing", None)
    if callable(severity_routing):
        severity_routing = severity_routing()
    channel_priority = getattr(settings, "channel_priority", None)
    if callable(channel_priority):
        channel_priority = channel_priority()
    # 免打扰按用户时区判定（PRD 22.4.4.2）：settings.timezone 由 APP_TIMEZONE 派生。
    user_timezone = getattr(settings, "timezone", None) or dt.UTC

    counts = {"SENT": 0, "SUPPRESSED": 0, "FAILED": 0, "DEFERRED": 0, "QUIET": 0, "AGGREGATED": 0}
    for event in rows:
        push_mode = getattr(event, "push_mode", "PUSH")
        if push_mode in ("AGGREGATE", "DIGEST"):
            # AGGREGATE/DIGEST 事件**永不单独推送**（PRD 22.4.4 规则 1/2），
            # 内容由后续汇总报告消费。这里必须**保持 PENDING**：
            # 若置为 SUPPRESSED（终态），事件再也不会被扫描到，
            # 汇总报告也就永远拿不到它——通知彻底消失。
            # 不扣配额、不投递、不写去重/冷却键。
            counts["AGGREGATED"] += 1
            logger.info(
                "anomaly_delivery_aggregated",
                extra={
                    "anomaly_event_id": event.anomaly_event_id,
                    "push_mode": push_mode,
                },
            )
            continue

        if _in_quiet_hours(quiet_hours, now(), tz=user_timezone) and not (
            event.severity == "CRITICAL" and critical_bypass
        ):
            counts["QUIET"] += 1
            continue

        plan = plan_delivery(
            severity=event.severity,
            channel_enabled=channel_enabled,
            delivery_mode=delivery_mode,
            channel_priority=channel_priority,
            severity_routing=severity_routing,
        )
        if not plan.targets:
            # 渠道全关或路由无可用目标：不扣配额、不投递，事件置为 SUPPRESSED。
            event.notification_status = "SUPPRESSED"
            counts["SUPPRESSED"] += 1
            logger.info(
                "anomaly_delivery_suppressed",
                extra={
                    "anomaly_event_id": event.anomaly_event_id,
                    "reason": plan.reason,
                    "delivery_mode": delivery_mode,
                },
            )
            db.commit()
            continue

        # 账户级配额（PRD 22.4.4.2）：投递前占用额度；CRITICAL 豁免；超限非 CRITICAL 进入 DEFERRED。
        quota = await try_charge(
            redis,
            anomaly_event_id=event.anomaly_event_id,
            severity=event.severity,
            limit=daily_quota,
            now=now(),
        )
        if not quota.allowed:
            event.notification_status = "DEFERRED"
            counts["DEFERRED"] += 1
            db.commit()
            continue

        try:
            outcome = await deliver_anomaly(db, redis, event, settings=settings)
        except Exception:
            # 未预期异常（如渲染/模板/Redis 错误）：本条记 FAILED 并回滚本条未提交的写入，
            # 其余事件继续处理。绝不能让一条坏数据拖垮整批投递。
            logger.exception(
                "anomaly_delivery_exception",
                extra={"anomaly_event_id": event.anomaly_event_id},
            )
            db.rollback()
            event.notification_status = "FAILED"
            counts["FAILED"] += 1
            db.commit()
            continue

        if outcome.status == "SUCCESS":
            # 投递成功：写去重键与冷却键，状态置为 SENT。
            # revision 必须与投递前检查时用的完全一致（L-27）：
            # 去重键是 (fingerprint, revision)，写错 revision 等于写了一个
            # 永远不会被检查到的键——升级投递会被反复重投。
            await mark_delivered(
                redis,
                fingerprint=event.fingerprint,
                revision=event.revision,
                cooldown_key=event.cooldown_key,
                severity=event.severity,
                fired_at=event.detected_at,
                critical_seconds=settings.NOTIFY_COOLDOWN_CRITICAL_SECONDS,
                warn_seconds=settings.NOTIFY_COOLDOWN_WARN_SECONDS,
                dedup_ttl_seconds=settings.NOTIFY_DEDUP_TTL_SECONDS,
            )
            event.notification_status = "SENT"
            counts["SENT"] += 1
        elif outcome.status == "SKIPPED":
            # 去重命中：该 (fingerprint, revision) 已投递过，不再写 Redis。
            event.notification_status = "SUPPRESSED"
            counts["SUPPRESSED"] += 1
        else:
            event.notification_status = "FAILED"
            counts["FAILED"] += 1
            logger.warning(
                "anomaly_delivery_failed",
                extra={"anomaly_event_id": event.anomaly_event_id, "error": outcome.error},
            )

        db.commit()

    return counts


async def replay_dead_letter(
    db: Session,
    redis: Redis,
    dead_letter_id: str,
    *,
    settings: Settings,
) -> str:
    """重放一条死信（PRD 22.4.5「Dashboard 可见并可手动重发」）。

    返回 ``REPLAYED`` / ``REPLAY_FAILED`` / ``UNREPLAYABLE`` / ``NOT_FOUND`` /
    ``ALREADY_RESOLVED``。

    **限制**：``notification_dead_letters.payload_ref`` 只存 payload 摘要，不存原文，
    因此重放只能依据 ``notification_events.anomaly_event_id`` 重新渲染。
    没有关联异动事件的死信（如测试消息）无法重放，标记为 ``UNREPLAYABLE`` 并结案，
    而不是假装重发成功。
    """
    from aicrypto.infrastructure.database.models.notification import (
        NotificationDeadLetter,
        NotificationEvent,
    )

    letter = db.get(NotificationDeadLetter, dead_letter_id)
    if letter is None:
        return "NOT_FOUND"
    if letter.resolved_at is not None:
        return "ALREADY_RESOLVED"

    record = db.get(NotificationEvent, letter.notification_event_id)
    anomaly_event = (
        db.get(AnomalyEvent, record.anomaly_event_id)
        if record is not None and record.anomaly_event_id
        else None
    )
    if anomaly_event is None:
        letter.resolution = "UNREPLAYABLE"
        letter.resolved_at = now()
        db.commit()
        logger.warning(
            "dead_letter_unreplayable",
            extra={"dead_letter_id": dead_letter_id},
        )
        return "UNREPLAYABLE"

    outcome = await deliver_anomaly(db, redis, anomaly_event, settings=settings)
    if outcome.status == "SUCCESS":
        await mark_delivered(
            redis,
            fingerprint=anomaly_event.fingerprint,
            revision=anomaly_event.revision,
            cooldown_key=anomaly_event.cooldown_key,
            severity=anomaly_event.severity,
            fired_at=anomaly_event.detected_at,
            critical_seconds=settings.NOTIFY_COOLDOWN_CRITICAL_SECONDS,
            warn_seconds=settings.NOTIFY_COOLDOWN_WARN_SECONDS,
            dedup_ttl_seconds=settings.NOTIFY_DEDUP_TTL_SECONDS,
        )
        anomaly_event.notification_status = "SENT"
        letter.resolution = "REPLAYED"
        letter.resolved_at = now()
        db.commit()
        return "REPLAYED"

    # 重放仍失败：保留未结案状态，便于稍后再次重放；记录最近一次结果。
    letter.resolution = "REPLAY_FAILED"
    db.commit()
    return "REPLAY_FAILED"


__all__ = [
    "PENDING_BATCH_LIMIT",
    "SUPPORTED_CHANNELS",
    "DeliveryPlan",
    "deliver_pending_anomalies",
    "plan_delivery",
    "replay_dead_letter",
]
