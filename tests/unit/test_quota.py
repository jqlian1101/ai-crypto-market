"""账户级每日配额判定（PRD 22.4.4.2）。

覆盖：UTC 日归属、CRITICAL 豁免、同事件只扣一次、超限判定。
纯函数测试，不依赖 Redis。
"""

from __future__ import annotations

import datetime as dt

import pytest

from aicrypto.domain.anomaly.quota import (
    daily_quota_redis_key,
    decide_quota,
    quota_charge_marker_key,
    quota_day_key,
)


def test_quota_day_is_utc_not_local() -> None:
    """配额按 UTC 日（PRD 22.4.4.2 第 5 条）。北京时间 00:30 仍属于前一个 UTC 日。"""
    beijing_0030 = dt.datetime(2026, 11, 29, 0, 30, tzinfo=dt.timezone(dt.timedelta(hours=8)))
    assert quota_day_key(beijing_0030) == "2026-11-28"


def test_quota_day_rolls_at_utc_midnight() -> None:
    before = dt.datetime(2026, 11, 28, 23, 59, 59, tzinfo=dt.UTC)
    after = dt.datetime(2026, 11, 29, 0, 0, 0, tzinfo=dt.UTC)
    assert daily_quota_redis_key(before) != daily_quota_redis_key(after)


def test_naive_datetime_is_rejected() -> None:
    """无时区时间直接报错，避免静默按本地时间归日。"""
    with pytest.raises(ValueError):
        quota_day_key(dt.datetime(2026, 11, 28, 12, 0))


def test_critical_bypasses_even_when_exhausted() -> None:
    decision = decide_quota(severity="CRITICAL", used=60, limit=60, already_charged=False)
    assert decision.allowed
    assert decision.reason == "CRITICAL_BYPASS"


def test_warn_allowed_under_limit() -> None:
    assert decide_quota(severity="WARN", used=59, limit=60, already_charged=False).allowed


def test_warn_denied_at_limit() -> None:
    decision = decide_quota(severity="WARN", used=60, limit=60, already_charged=False)
    assert not decision.allowed
    assert decision.reason == "QUOTA_EXCEEDED"


def test_already_charged_event_is_not_recharged_even_if_exhausted() -> None:
    """重试不重复扣减：已扣过的事件即使额度已满也放行，且不再计数。"""
    decision = decide_quota(severity="WARN", used=60, limit=60, already_charged=True)
    assert decision.allowed
    assert decision.reason == "ALREADY_CHARGED"


def test_zero_limit_denies_non_critical() -> None:
    """NOTIFY_DAILY_QUOTA=0 表示非 CRITICAL 全部进入 DEFERRED。"""
    assert not decide_quota(severity="WARN", used=0, limit=0, already_charged=False).allowed
    assert decide_quota(severity="CRITICAL", used=0, limit=0, already_charged=False).allowed


def test_marker_key_is_per_event() -> None:
    assert quota_charge_marker_key("evt_a") != quota_charge_marker_key("evt_b")
