"""异动自动投递编排测试（PRD 22.4.4.1）。

重点验证状态机：只有投递成功才写去重/冷却键；失败不写，保证可重试。
投递与 Redis 以 monkeypatch 替换，不依赖外部服务。
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

import pytest

from aicrypto.services import notification_dispatch as dispatch


@dataclass
class FakeSession:
    _rows: list[Any] = field(default_factory=list)
    commits: int = 0
    mark_kwargs: list[dict[str, Any]] = field(default_factory=list)
    preferences: Any = None
    rollbacks: int = 0

    def scalars(self, _stmt: Any) -> list[Any]:
        return list(self._rows)

    def get(self, _model: Any, _key: str) -> Any:
        return self.preferences

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1


@dataclass(frozen=True)
class Outcome:
    status: str
    error: str | None = None


def _event(fp: str, revision: int = 0) -> SimpleNamespace:
    return SimpleNamespace(
        anomaly_event_id=f"evt_{fp}",
        fingerprint=fp,
        revision=revision,
        cooldown_key=f"BTCUSDT:{fp}",
        severity="WARN",
        detected_at=dt.datetime(2026, 11, 20, tzinfo=dt.UTC),
        notification_status="PENDING",
    )


def _settings(
    critical: int = 300,
    warn: int = 1800,
    dedup_ttl: int = 86400,
    quota: int = 1000,
    timezone: dt.tzinfo = dt.UTC,
) -> SimpleNamespace:
    """仅含投递编排所需字段的配置替身（TTL 与配额必须显式给出，不得依赖默认值）。"""
    return SimpleNamespace(
        NOTIFY_COOLDOWN_CRITICAL_SECONDS=critical,
        NOTIFY_COOLDOWN_WARN_SECONDS=warn,
        NOTIFY_DEDUP_TTL_SECONDS=dedup_ttl,
        NOTIFY_DAILY_QUOTA=quota,
        timezone=timezone,
    )


@pytest.fixture(autouse=True)
def _fixed_dispatch_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """状态机测试固定在免打扰窗口外，不依赖执行机器的 UTC 时间。"""
    monkeypatch.setattr(dispatch, "now", lambda: dt.datetime(2026, 11, 20, 12, 0, tzinfo=dt.UTC))


@pytest.fixture(autouse=True)
def _quota_allows_all(monkeypatch: pytest.MonkeyPatch) -> None:
    """默认放行配额，让原有投递编排用例只关注状态机本身。

    配额的真实判定由 ``tests/unit/test_quota.py`` 覆盖。
    """

    async def allow(redis: Any, **kwargs: Any) -> Any:
        from aicrypto.domain.anomaly.quota import QuotaDecision

        return QuotaDecision(True, "OK")

    monkeypatch.setattr(dispatch, "try_charge", allow)


async def _run(
    monkeypatch: pytest.MonkeyPatch,
    events: list[SimpleNamespace],
    outcomes: dict[str, Outcome],
) -> tuple[dict[str, int], list[str], FakeSession]:
    marked: list[str] = []
    mark_kwargs: list[dict[str, Any]] = []

    async def fake_deliver(db: Any, redis: Any, event: Any, *, settings: Any) -> Outcome:
        return outcomes[event.fingerprint]

    async def fake_mark(redis: Any, *, fingerprint: str, **kwargs: Any) -> None:
        marked.append(fingerprint)
        mark_kwargs.append({"fingerprint": fingerprint, **kwargs})

    monkeypatch.setattr(dispatch, "deliver_anomaly", fake_deliver)
    monkeypatch.setattr(dispatch, "mark_delivered", fake_mark)

    session = FakeSession(_rows=events)
    counts = await dispatch.deliver_pending_anomalies(
        session,  # type: ignore[arg-type]
        object(),  # type: ignore[arg-type]
        settings=_settings(),  # type: ignore[arg-type]
    )
    session.mark_kwargs = mark_kwargs  # type: ignore[attr-defined]
    return counts, marked, session


def test_quiet_hours_supports_normal_and_overnight_ranges() -> None:
    assert dispatch._in_quiet_hours("09:00-17:00", dt.datetime(2026, 11, 20, 12, 0))
    assert not dispatch._in_quiet_hours("09:00-17:00", dt.datetime(2026, 11, 20, 18, 0))
    assert dispatch._in_quiet_hours("22:00-07:00", dt.datetime(2026, 11, 20, 23, 0))
    assert dispatch._in_quiet_hours("22:00-07:00", dt.datetime(2026, 11, 20, 6, 0))


async def test_deferred_event_is_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    ev = _event("fp_deferred")
    ev.notification_status = "DEFERRED"
    counts, marked, _ = await _run(monkeypatch, [ev], {"fp_deferred": Outcome("SUCCESS")})
    assert ev.notification_status == "SENT"
    assert counts["SENT"] == 1
    assert marked == ["fp_deferred"]


async def test_quiet_hours_leaves_event_pending_without_quota_or_delivery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ev = _event("fp_quiet")
    settings = _settings()
    settings.NOTIFY_QUIET_HOURS = "00:00-23:59"
    delivered: list[str] = []

    async def fake_deliver(db: Any, redis: Any, event: Any, *, settings: Any) -> Outcome:
        delivered.append(event.fingerprint)
        return Outcome("SUCCESS")

    monkeypatch.setattr(dispatch, "deliver_anomaly", fake_deliver)
    counts = await dispatch.deliver_pending_anomalies(
        FakeSession(_rows=[ev]),
        object(),
        settings=settings,  # type: ignore[arg-type]
    )
    assert ev.notification_status == "PENDING"
    assert counts["QUIET"] == 1
    assert delivered == []


# ---------------------------------------------------------------------------
# 免打扰按用户时区判定（PRD 22.4.4.2 v2.3：NOTIFY_QUIET_HOURS 按 APP_TIMEZONE 解释）
# ---------------------------------------------------------------------------


async def test_quiet_hours_are_judged_in_user_timezone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """用户时区 Asia/Shanghai 的 20:00 处于 18:00-23:00 静默窗口内。

    固定时钟是 UTC 12:00（= 上海 20:00）。按 UTC 判定会落在窗口外而放行，
    按用户时区判定才落在窗口内。这正是 PRD 22.4.4.2 的时区约定。
    """
    shanghai = ZoneInfo("Asia/Shanghai")
    settings = _settings(timezone=shanghai)
    settings.NOTIFY_QUIET_HOURS = "18:00-23:00"
    delivered: list[str] = []

    async def fake_deliver(db: Any, redis: Any, event: Any, *, settings: Any) -> Outcome:
        delivered.append(event.fingerprint)
        return Outcome("SUCCESS")

    monkeypatch.setattr(dispatch, "deliver_anomaly", fake_deliver)
    counts = await dispatch.deliver_pending_anomalies(
        FakeSession(_rows=[_event("fp_tz_in")]),
        object(),  # type: ignore[arg-type]
        settings=settings,  # type: ignore[arg-type]
    )
    assert counts["QUIET"] == 1
    assert delivered == []


async def test_quiet_hours_outside_user_timezone_window_delivers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """用户时区 Asia/Shanghai 的 20:00 不在 09:00-17:00 窗口内：必须投递。

    与上一条构成一对：不能只判窗口内，也不能把一切判成静默。
    """
    shanghai = ZoneInfo("Asia/Shanghai")
    settings = _settings(timezone=shanghai)
    settings.NOTIFY_QUIET_HOURS = "09:00-17:00"
    delivered: list[str] = []

    async def fake_deliver(db: Any, redis: Any, event: Any, *, settings: Any) -> Outcome:
        delivered.append(event.fingerprint)
        return Outcome("SUCCESS")

    async def fake_mark(redis: Any, **kwargs: Any) -> None:
        return None

    monkeypatch.setattr(dispatch, "deliver_anomaly", fake_deliver)
    monkeypatch.setattr(dispatch, "mark_delivered", fake_mark)
    counts = await dispatch.deliver_pending_anomalies(
        FakeSession(_rows=[_event("fp_tz_out")]),
        object(),  # type: ignore[arg-type]
        settings=settings,  # type: ignore[arg-type]
    )
    assert counts["QUIET"] == 0
    assert delivered == ["fp_tz_out"]


def test_in_quiet_hours_converts_aware_moment_to_given_tz() -> None:
    """带时区的时刻按给定时区换算后再比较，无时区输入按 UTC 解释。"""
    utc = dt.UTC
    shanghai = dt.timezone(dt.timedelta(hours=8))
    # UTC 12:00 = 上海 20:00
    moment = dt.datetime(2026, 11, 20, 12, 0, tzinfo=utc)
    assert dispatch._in_quiet_hours("09:00-17:00", moment, tz=utc) is True
    assert dispatch._in_quiet_hours("09:00-17:00", moment, tz=shanghai) is False
    assert dispatch._in_quiet_hours("18:00-23:00", moment, tz=shanghai) is True
    # 无时区输入按 UTC 解释（与 common.clock 的口径一致），不得静默按本机时区。
    naive = dt.datetime(2026, 11, 20, 12, 0)
    assert dispatch._in_quiet_hours("09:00-17:00", naive, tz=utc) is True
    assert dispatch._in_quiet_hours("09:00-17:00", naive, tz=shanghai) is False


# ---------------------------------------------------------------------------
# AGGREGATE 事件不得被抑制（PRD 22.4.4 规则 1：永不单独推送，内容进汇总报告）
# ---------------------------------------------------------------------------


async def test_aggregate_event_is_held_for_digest_not_suppressed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``push_mode=AGGREGATE`` 的事件既不单独投递，也**不得**置为 SUPPRESSED。

    SUPPRESSED 是终态：一旦写入，事件永远不会再被扫描到，
    它的内容也就永远进不了下一个汇总报告——通知彻底消失。
    正确状态是保持在 PENDING 由汇总报告消费，且不扣配额、不投递。
    """
    delivered: list[str] = []
    charged: list[str] = []

    async def fake_deliver(db: Any, redis: Any, event: Any, *, settings: Any) -> Outcome:
        delivered.append(event.fingerprint)
        return Outcome("SUCCESS")

    async def charge(redis: Any, **kwargs: Any) -> Any:
        charged.append(kwargs["anomaly_event_id"])
        from aicrypto.domain.anomaly.quota import QuotaDecision

        return QuotaDecision(True, "OK")

    monkeypatch.setattr(dispatch, "deliver_anomaly", fake_deliver)
    monkeypatch.setattr(dispatch, "try_charge", charge)

    ev = _event("fp_agg")
    ev.push_mode = "AGGREGATE"
    counts = await dispatch.deliver_pending_anomalies(
        FakeSession(_rows=[ev]),
        object(),  # type: ignore[arg-type]
        settings=_settings(),  # type: ignore[arg-type]
    )

    assert ev.notification_status == "PENDING"
    assert counts["AGGREGATED"] == 1
    assert counts["SUPPRESSED"] == 0
    assert delivered == []
    assert charged == []


async def test_push_event_still_delivered(monkeypatch: pytest.MonkeyPatch) -> None:
    """对照：``push_mode=PUSH`` 的事件照常投递，AGGREGATE 分支不得误伤它。"""
    ev = _event("fp_push")
    ev.push_mode = "PUSH"
    counts, marked, _ = await _run(monkeypatch, [ev], {"fp_push": Outcome("SUCCESS")})

    assert ev.notification_status == "SENT"
    assert counts["SENT"] == 1
    assert counts["AGGREGATED"] == 0
    assert marked == ["fp_push"]


async def test_success_marks_sent_and_writes_redis(monkeypatch: pytest.MonkeyPatch) -> None:
    ev = _event("fp_ok")
    counts, marked, _ = await _run(monkeypatch, [ev], {"fp_ok": Outcome("SUCCESS")})

    assert ev.notification_status == "SENT"
    assert counts["SENT"] == 1
    assert counts["SUPPRESSED"] == 0
    assert counts["FAILED"] == 0
    assert marked == ["fp_ok"]


async def test_failure_marks_failed_and_does_not_write_redis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """失败不得写去重/冷却键，否则会永久吞掉这条告警（PRD 22.4.4.1）。"""
    ev = _event("fp_fail")
    counts, marked, _ = await _run(
        monkeypatch, [ev], {"fp_fail": Outcome("FAILED", error="飞书 HTTP 500")}
    )

    assert ev.notification_status == "FAILED"
    assert counts["FAILED"] == 1
    assert marked == []


async def test_dedup_hit_marks_suppressed_without_redis_write(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ev = _event("fp_dup")
    counts, marked, _ = await _run(monkeypatch, [ev], {"fp_dup": Outcome("SKIPPED")})

    assert ev.notification_status == "SUPPRESSED"
    assert counts["SUPPRESSED"] == 1
    assert marked == []


async def test_quota_exceeded_marks_deferred_without_delivery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """超限的非 CRITICAL 进入 DEFERRED：不投递、不写去重/冷却键（PRD 22.4.4.2）。"""
    from aicrypto.domain.anomaly.quota import QuotaDecision

    async def deny(redis: Any, **kwargs: Any) -> QuotaDecision:
        return QuotaDecision(False, "QUOTA_EXCEEDED")

    delivered: list[str] = []

    async def fake_deliver(db: Any, redis: Any, event: Any, *, settings: Any) -> Outcome:
        delivered.append(event.fingerprint)
        return Outcome("SUCCESS")

    monkeypatch.setattr(dispatch, "try_charge", deny)
    monkeypatch.setattr(dispatch, "deliver_anomaly", fake_deliver)
    marked: list[str] = []

    async def fake_mark(redis: Any, *, fingerprint: str, **kwargs: Any) -> None:
        marked.append(fingerprint)

    monkeypatch.setattr(dispatch, "mark_delivered", fake_mark)

    ev = _event("fp_over")
    counts = await dispatch.deliver_pending_anomalies(
        FakeSession(_rows=[ev]),  # type: ignore[arg-type]
        object(),  # type: ignore[arg-type]
        settings=_settings(),  # type: ignore[arg-type]
    )

    assert ev.notification_status == "DEFERRED"
    assert counts["DEFERRED"] == 1
    assert delivered == []
    assert marked == []


async def test_one_failure_does_not_block_rest_of_batch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events = [_event("a"), _event("b"), _event("c")]
    outcomes = {
        "a": Outcome("SUCCESS"),
        "b": Outcome("FAILED", error="x"),
        "c": Outcome("SUCCESS"),
    }
    counts, marked, session = await _run(monkeypatch, events, outcomes)

    assert counts["SENT"] == 2
    assert counts["FAILED"] == 1
    assert marked == ["a", "c"]
    assert session.commits == 3  # 逐条提交，单条失败不影响其余


async def test_mark_delivered_uses_event_revision(monkeypatch: pytest.MonkeyPatch) -> None:
    """L-27：写去重键的 revision 必须等于事件的 revision。

    去重键是 ``(fingerprint, revision)``。若写入时固定用 0，
    升级投递（revision>0）会写下一个**永远不会被检查**的键——
    下一轮扫描查不到「已投递」，于是**反复重投**同一事件。
    """
    ev = _event("fp_upgraded", revision=1)
    _, marked, session = await _run(monkeypatch, [ev], {"fp_upgraded": Outcome("SUCCESS")})

    assert marked == ["fp_upgraded"]
    assert len(session.mark_kwargs) == 1
    assert session.mark_kwargs[0]["revision"] == 1


async def test_configured_cooldown_seconds_reach_mark_delivered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """NOTIFY_COOLDOWN_* 必须真正传到 Redis TTL 的写入处，而不是被默认值吞掉。"""
    captured: list[dict[str, Any]] = []

    async def fake_deliver(db: Any, redis: Any, event: Any, *, settings: Any) -> Outcome:
        return Outcome("SUCCESS")

    async def fake_mark(redis: Any, **kwargs: Any) -> None:
        captured.append(kwargs)

    monkeypatch.setattr(dispatch, "deliver_anomaly", fake_deliver)
    monkeypatch.setattr(dispatch, "mark_delivered", fake_mark)

    await dispatch.deliver_pending_anomalies(
        FakeSession(_rows=[_event("fp_cfg")]),  # type: ignore[arg-type]
        object(),  # type: ignore[arg-type]
        settings=_settings(critical=42, warn=777),  # type: ignore[arg-type]
    )

    assert captured[0]["critical_seconds"] == 42
    assert captured[0]["warn_seconds"] == 777


async def test_zero_revision_is_passed_explicitly(monkeypatch: pytest.MonkeyPatch) -> None:
    """revision=0 也必须显式传递——不给默认值，避免调用方漏传后静默走错键。"""
    ev = _event("fp_zero")
    _, _, session = await _run(monkeypatch, [ev], {"fp_zero": Outcome("SUCCESS")})

    assert session.mark_kwargs[0]["revision"] == 0


# ---------------------------------------------------------------------------
# 偏好消费：daily_quota / channel_enabled / delivery_mode（PRD 22.4.4.2）
# ---------------------------------------------------------------------------


def _preferences(
    *,
    daily_quota: int = 60,
    channel_enabled: dict[str, bool] | None = None,
    delivery_mode: str = "broadcast",
) -> SimpleNamespace:
    return SimpleNamespace(
        daily_quota=daily_quota,
        quiet_hours="00:00-07:00",
        critical_bypass_quiet=False,
        channel_enabled={"feishu": True} if channel_enabled is None else channel_enabled,
        delivery_mode=delivery_mode,
    )


def test_plan_broadcast_targets_enabled_supported_channels() -> None:
    plan = dispatch.plan_delivery(
        severity="WARN",
        channel_enabled={"feishu": True, "wecom_app": True},
        delivery_mode="broadcast",
    )
    assert plan.targets == ["feishu"]
    assert plan.reason == "OK"


def test_plan_all_channels_disabled_suppresses() -> None:
    plan = dispatch.plan_delivery(
        severity="WARN",
        channel_enabled={"feishu": False},
        delivery_mode="broadcast",
    )
    assert plan.targets == []
    assert plan.reason == "CHANNEL_DISABLED"


def test_plan_only_unimplemented_channel_is_not_silently_sent_to_feishu() -> None:
    """启用的是未实现渠道时不得静默改发飞书，否则用户以为消息走了别的渠道。"""
    plan = dispatch.plan_delivery(
        severity="WARN",
        channel_enabled={"feishu": False, "wecom_app": True},
        delivery_mode="broadcast",
    )
    assert plan.targets == []
    assert plan.reason == "CHANNEL_UNSUPPORTED"


def test_plan_first_success_respects_priority_and_supported_channels() -> None:
    plan = dispatch.plan_delivery(
        severity="WARN",
        channel_enabled={"feishu": True, "wecom_app": True},
        delivery_mode="first_success",
        channel_priority=["wecom_app", "feishu"],
    )
    # wecom_app 未实现：跳过它找到下一个已实现渠道，而不是整个放弃。
    assert plan.targets == ["feishu"]


def test_plan_first_success_single_channel_same_as_broadcast() -> None:
    broadcast = dispatch.plan_delivery(
        severity="WARN", channel_enabled={"feishu": True}, delivery_mode="broadcast"
    )
    first = dispatch.plan_delivery(
        severity="WARN", channel_enabled={"feishu": True}, delivery_mode="first_success"
    )
    assert broadcast.targets == first.targets == ["feishu"]


def test_plan_severity_routing_to_unimplemented_channel_suppresses() -> None:
    """路由到未实现渠道：抑制而非改发飞书（单渠道下的明确限制）。"""
    plan = dispatch.plan_delivery(
        severity="CRITICAL",
        channel_enabled={"feishu": True, "wecom_app": True},
        delivery_mode="severity_routing",
        severity_routing={"CRITICAL": ["wecom_app"]},
    )
    assert plan.targets == []
    assert plan.reason == "ROUTING_NO_TARGET"


def test_plan_severity_routing_to_feishu_targets_feishu() -> None:
    plan = dispatch.plan_delivery(
        severity="INFO",
        channel_enabled={"feishu": True},
        delivery_mode="severity_routing",
        severity_routing={"INFO": ["feishu"]},
    )
    assert plan.targets == ["feishu"]


async def test_preferences_daily_quota_overrides_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """偏好表的 daily_quota 必须真正传给配额判定，而不是继续读 settings。"""
    limits: list[int] = []

    async def allow(redis: Any, **kwargs: Any) -> Any:
        limits.append(kwargs["limit"])
        from aicrypto.domain.anomaly.quota import QuotaDecision

        return QuotaDecision(True, "OK")

    async def fake_deliver(db: Any, redis: Any, event: Any, *, settings: Any) -> Outcome:
        return Outcome("SUCCESS")

    async def fake_mark(redis: Any, **kwargs: Any) -> None:
        return None

    monkeypatch.setattr(dispatch, "try_charge", allow)
    monkeypatch.setattr(dispatch, "deliver_anomaly", fake_deliver)
    monkeypatch.setattr(dispatch, "mark_delivered", fake_mark)

    session = FakeSession(_rows=[_event("fp_pref_quota")], preferences=_preferences(daily_quota=7))
    await dispatch.deliver_pending_anomalies(
        session,  # type: ignore[arg-type]
        object(),  # type: ignore[arg-type]
        settings=_settings(quota=1000),  # type: ignore[arg-type]
    )

    assert limits == [7]


async def test_channel_disabled_suppresses_without_quota_or_delivery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    charged: list[str] = []
    delivered: list[str] = []

    async def charge(redis: Any, **kwargs: Any) -> Any:
        charged.append(kwargs["anomaly_event_id"])
        from aicrypto.domain.anomaly.quota import QuotaDecision

        return QuotaDecision(True, "OK")

    async def fake_deliver(db: Any, redis: Any, event: Any, *, settings: Any) -> Outcome:
        delivered.append(event.fingerprint)
        return Outcome("SUCCESS")

    monkeypatch.setattr(dispatch, "try_charge", charge)
    monkeypatch.setattr(dispatch, "deliver_anomaly", fake_deliver)

    ev = _event("fp_disabled")
    session = FakeSession(_rows=[ev], preferences=_preferences(channel_enabled={"feishu": False}))
    counts = await dispatch.deliver_pending_anomalies(
        session,  # type: ignore[arg-type]
        object(),  # type: ignore[arg-type]
        settings=_settings(),  # type: ignore[arg-type]
    )

    assert ev.notification_status == "SUPPRESSED"
    assert counts["SUPPRESSED"] == 1
    assert charged == []
    assert delivered == []


async def test_severity_routing_without_supported_target_suppresses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    delivered: list[str] = []

    async def fake_deliver(db: Any, redis: Any, event: Any, *, settings: Any) -> Outcome:
        delivered.append(event.fingerprint)
        return Outcome("SUCCESS")

    monkeypatch.setattr(dispatch, "deliver_anomaly", fake_deliver)
    settings = _settings()
    settings.severity_routing = {"WARN": ["wecom_app"]}
    settings.channel_priority = ["feishu"]

    ev = _event("fp_routed_away")
    session = FakeSession(
        _rows=[ev],
        preferences=_preferences(
            channel_enabled={"feishu": True, "wecom_app": True},
            delivery_mode="severity_routing",
        ),
    )
    counts = await dispatch.deliver_pending_anomalies(
        session,  # type: ignore[arg-type]
        object(),  # type: ignore[arg-type]
        settings=settings,  # type: ignore[arg-type]
    )

    assert ev.notification_status == "SUPPRESSED"
    assert counts["SUPPRESSED"] == 1
    assert delivered == []


async def test_unexpected_exception_is_isolated_to_one_event(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """deliver_anomaly 抛出未预期异常时：本条 FAILED 并回滚，后续事件继续。"""
    calls: list[str] = []

    async def flaky(db: Any, redis: Any, event: Any, *, settings: Any) -> Outcome:
        calls.append(event.fingerprint)
        if event.fingerprint == "boom":
            raise RuntimeError("渲染模板缺失变量")
        return Outcome("SUCCESS")

    async def fake_mark(redis: Any, **kwargs: Any) -> None:
        return None

    monkeypatch.setattr(dispatch, "deliver_anomaly", flaky)
    monkeypatch.setattr(dispatch, "mark_delivered", fake_mark)

    bad, good = _event("boom"), _event("ok_after")
    session = FakeSession(_rows=[bad, good])
    counts = await dispatch.deliver_pending_anomalies(
        session,  # type: ignore[arg-type]
        object(),  # type: ignore[arg-type]
        settings=_settings(),  # type: ignore[arg-type]
    )

    assert calls == ["boom", "ok_after"]
    assert bad.notification_status == "FAILED"
    assert good.notification_status == "SENT"
    assert counts["FAILED"] == 1
    assert counts["SENT"] == 1
    assert session.rollbacks == 1


class ReplaySession(FakeSession):
    """按主键返回对象的会话替身，用于死信重放。"""

    objects: ClassVar[dict[tuple[str, str], Any]] = {}

    def get(self, model: Any, key: str) -> Any:  # type: ignore[override]
        return self.objects.get((model.__name__, key))


def _dead_letter(*, resolved: bool = False, anomaly_event_id: str | None = "evt_dlq") -> Any:
    return SimpleNamespace(
        dead_letter_id="dlq_1",
        notification_event_id="ntf_1",
        resolution=None,
        resolved_at=dt.datetime(2026, 11, 20) if resolved else None,
    )


def _status_event(anomaly_event_id: str | None) -> Any:
    return SimpleNamespace(anomaly_event_id=anomaly_event_id)


def _anomaly_for_replay() -> Any:
    ev = _event("fp_dlq")
    ev.notification_status = "FAILED"
    return ev


def _replay_session(
    letter: Any, record: Any, anomaly: Any
) -> ReplaySession:
    from aicrypto.infrastructure.database.models.anomaly import AnomalyEvent
    from aicrypto.infrastructure.database.models.notification import (
        NotificationDeadLetter,
        NotificationEvent,
    )

    session = ReplaySession()
    session.objects = {
        (NotificationDeadLetter.__name__, letter.dead_letter_id): letter,
        (NotificationEvent.__name__, letter.notification_event_id): record,
        (AnomalyEvent.__name__, record.anomaly_event_id): anomaly,
    }
    return session


async def test_replay_dead_letter_success_marks_resolved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_deliver(db: Any, redis: Any, event: Any, *, settings: Any) -> Outcome:
        return Outcome("SUCCESS")

    async def fake_mark(redis: Any, **kwargs: Any) -> None:
        return None

    monkeypatch.setattr(dispatch, "deliver_anomaly", fake_deliver)
    monkeypatch.setattr(dispatch, "mark_delivered", fake_mark)

    letter = _dead_letter()
    anomaly = _anomaly_for_replay()
    session = _replay_session(letter, _status_event(anomaly.anomaly_event_id), anomaly)

    result = await dispatch.replay_dead_letter(
        session,  # type: ignore[arg-type]
        object(),  # type: ignore[arg-type]
        "dlq_1",
        settings=_settings(),  # type: ignore[arg-type]
    )

    assert result == "REPLAYED"
    assert letter.resolution == "REPLAYED"
    assert letter.resolved_at is not None
    assert anomaly.notification_status == "SENT"


async def test_replay_dead_letter_without_anomaly_is_unreplayable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """payload_ref 只是摘要：无关联异动事件时不能假装重发成功。"""
    letter = _dead_letter()
    session = _replay_session(letter, _status_event(None), None)

    result = await dispatch.replay_dead_letter(
        session,  # type: ignore[arg-type]
        object(),  # type: ignore[arg-type]
        "dlq_1",
        settings=_settings(),  # type: ignore[arg-type]
    )

    assert result == "UNREPLAYABLE"
    assert letter.resolution == "UNREPLAYABLE"
    assert letter.resolved_at is not None


async def test_replay_dead_letter_already_resolved_is_noop() -> None:
    letter = _dead_letter(resolved=True)
    session = _replay_session(letter, _status_event("evt_dlq"), _anomaly_for_replay())

    result = await dispatch.replay_dead_letter(
        session,  # type: ignore[arg-type]
        object(),  # type: ignore[arg-type]
        "dlq_1",
        settings=_settings(),  # type: ignore[arg-type]
    )

    assert result == "ALREADY_RESOLVED"


async def test_replay_dead_letter_failure_stays_open(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_deliver(db: Any, redis: Any, event: Any, *, settings: Any) -> Outcome:
        return Outcome("FAILED", error="飞书 HTTP 500")

    monkeypatch.setattr(dispatch, "deliver_anomaly", fake_deliver)

    letter = _dead_letter()
    anomaly = _anomaly_for_replay()
    session = _replay_session(letter, _status_event(anomaly.anomaly_event_id), anomaly)

    result = await dispatch.replay_dead_letter(
        session,  # type: ignore[arg-type]
        object(),  # type: ignore[arg-type]
        "dlq_1",
        settings=_settings(),  # type: ignore[arg-type]
    )

    assert result == "REPLAY_FAILED"
    assert letter.resolution == "REPLAY_FAILED"
    assert letter.resolved_at is None


async def test_preferences_quiet_hours_used_over_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """偏好表 quiet_hours 覆盖 settings：00:00-23:59 时固定时钟 12:00 处于静默。"""
    delivered: list[str] = []

    async def fake_deliver(db: Any, redis: Any, event: Any, *, settings: Any) -> Outcome:
        delivered.append(event.fingerprint)
        return Outcome("SUCCESS")

    monkeypatch.setattr(dispatch, "deliver_anomaly", fake_deliver)
    settings = _settings()
    settings.NOTIFY_QUIET_HOURS = "00:00-00:01"

    ev = _event("fp_pref_quiet")
    prefs = _preferences()
    prefs.quiet_hours = "00:00-23:59"
    counts = await dispatch.deliver_pending_anomalies(
        FakeSession(_rows=[ev], preferences=prefs),  # type: ignore[arg-type]
        object(),  # type: ignore[arg-type]
        settings=settings,  # type: ignore[arg-type]
    )

    assert counts["QUIET"] == 1
    assert delivered == []
