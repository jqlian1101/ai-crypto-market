"""账户级每日配额的纯判定逻辑（PRD 22.4.4.2）。

规则：

- 配额按 **UTC 日** 计数（``NOTIFY_DAILY_QUOTA`` 与免打扰时区相互独立，见 PRD 22.4.4.2）；
- 只有账户级配额会被扣减；渠道级限流与规则级限额不在此模块；
- CRITICAL 豁免账户级配额，不占用额度，也不受超限影响；
- 同一 ``anomaly_event_id`` 只扣减一次，重试与升级投递的重复判定不重复扣减。

本模块只做判定，不读写存储。已用额度与已扣减集合由适配层注入。
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

QUOTA_KEY_PREFIX = "notify:quota:"


@dataclass(frozen=True, slots=True)
class QuotaDecision:
    allowed: bool
    reason: str


def quota_day_key(now: dt.datetime) -> str:
    """当前 UTC 日对应的配额键后缀，形如 ``2026-11-28``。

    ``now`` 必须是带时区的时间；无时区视为编程错误，直接报错，避免静默按本地时间归日。
    """
    if now.tzinfo is None:
        raise ValueError("quota_day_key 需要带时区的 datetime")
    return now.astimezone(dt.UTC).strftime("%Y-%m-%d")


def daily_quota_redis_key(now: dt.datetime) -> str:
    return f"{QUOTA_KEY_PREFIX}{quota_day_key(now)}"


def quota_charge_marker_key(anomaly_event_id: str) -> str:
    """同一事件只扣一次的幂等标记键。"""
    return f"notify:quota_charged:{anomaly_event_id}"


def decide_quota(
    *,
    severity: str,
    used: int,
    limit: int,
    already_charged: bool,
) -> QuotaDecision:
    """判定一条投递是否放行。

    - CRITICAL：豁免，恒放行；
    - 已扣减过（重试 / 再次投递）：不再受额度约束，放行且不重复扣；
    - 其余：``used < limit`` 放行，否则超限。
    """
    if severity == "CRITICAL":
        return QuotaDecision(True, "CRITICAL_BYPASS")
    if already_charged:
        return QuotaDecision(True, "ALREADY_CHARGED")
    if used < limit:
        return QuotaDecision(True, "OK")
    return QuotaDecision(False, "QUOTA_EXCEEDED")


__all__ = [
    "QUOTA_KEY_PREFIX",
    "QuotaDecision",
    "daily_quota_redis_key",
    "decide_quota",
    "quota_charge_marker_key",
    "quota_day_key",
]
