"""异动事件自动投递（PRD 22.4.4 / 22.4.4.1）。

流程：读取 ``notification_status = 'PENDING'`` 的异动事件 → 逐条投递 → 按结果更新状态。

约束：

- 投递成功后才写去重键与冷却键（``mark_delivered``）；失败不写，保证可重试；
- 状态映射：成功 → ``SENT``；去重命中 → ``SUPPRESSED``；耗尽或不可重试 → ``FAILED``；
- 单条失败不影响同批其余事件；每条独立提交，避免一条异常回滚整批。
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
from aicrypto.infrastructure.notifications.service import deliver_anomaly
from aicrypto.infrastructure.quota_state import try_charge

logger = logging.getLogger(__name__)

PENDING_BATCH_LIMIT = 50
_PREFERENCES_ID = "default"


def _parse_quiet_hours(value: str) -> tuple[dt.time, dt.time] | None:
    try:
        start_raw, end_raw = value.split("-", 1)
        start = dt.time.fromisoformat(start_raw)
        end = dt.time.fromisoformat(end_raw)
    except (TypeError, ValueError):
        return None
    return start, end


def _in_quiet_hours(value: str, moment: dt.datetime) -> bool:
    parsed = _parse_quiet_hours(value)
    if parsed is None:
        return False
    start, end = parsed
    current = moment.timetz().replace(tzinfo=None)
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

    counts = {"SENT": 0, "SUPPRESSED": 0, "FAILED": 0, "DEFERRED": 0, "QUIET": 0}
    for event in rows:
        if _in_quiet_hours(quiet_hours, now()) and not (
            event.severity == "CRITICAL" and critical_bypass
        ):
            counts["QUIET"] += 1
            continue
        # 账户级配额（PRD 22.4.4.2）：投递前占用额度；CRITICAL 豁免；超限非 CRITICAL 进入 DEFERRED。
        quota = await try_charge(
            redis,
            anomaly_event_id=event.anomaly_event_id,
            severity=event.severity,
            limit=settings.NOTIFY_DAILY_QUOTA,
            now=now(),
        )
        if not quota.allowed:
            event.notification_status = "DEFERRED"
            counts["DEFERRED"] += 1
            db.commit()
            continue

        outcome = await deliver_anomaly(db, redis, event, settings=settings)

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


__all__ = ["PENDING_BATCH_LIMIT", "deliver_pending_anomalies"]
