"""推送投递的重试与死信链路（PRD 22.4.5）。

覆盖：可重试错误按配置退避重试、不可重试错误立即放弃、
重试耗尽后写死信、成功时记录实际重试次数。
飞书发送与 sleep 均被替换，不发送真实通知。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import pytest

from aicrypto.infrastructure.database.models.notification import (
    NotificationDeadLetter,
    NotificationEvent,
)
from aicrypto.infrastructure.notifications import feishu, service


@dataclass
class FakeDb:
    added: list[Any] = field(default_factory=list)

    def add(self, obj: Any) -> None:
        self.added.append(obj)


def _settings(max_retries: int = 4, backoff: str = "1s,3s,10s,30s") -> SimpleNamespace:
    return SimpleNamespace(
        NOTIFY_MAX_RETRIES=max_retries,
        retry_backoff_seconds=[int(p[:-1]) for p in backoff.split(",")],
    )


def _error(message: str, *, retryable: bool, code: str | None = "500") -> Any:
    return feishu.FeishuDeliveryError(message, code=code, retryable=retryable)


async def _run(
    monkeypatch: pytest.MonkeyPatch,
    errors: list[Any],
) -> tuple[service.DeliveryOutcome, FakeDb, list[int]]:
    """按顺序抛出 ``errors`` 中的错误；耗尽后若仍有元素则继续抛最后一个。"""
    sleeps: list[int] = []

    async def fake_send(payload: Any, *, settings: Any) -> Any:
        exc = errors.pop(0) if errors else None
        if exc is not None:
            raise exc
        return feishu.FeishuResult(
            response_code="0",
            response_body={"code": 0},
            latency_ms=12,
            payload_bytes=10,
        )

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    monkeypatch.setattr(feishu, "send", fake_send)
    db = FakeDb()
    outcome = await service.deliver_test(
        db,  # type: ignore[arg-type]
        object(),  # type: ignore[arg-type]
        settings=_settings(),  # type: ignore[arg-type]
        sleep=fake_sleep,
    )
    return outcome, db, sleeps


def _events(db: FakeDb) -> list[NotificationEvent]:
    return [o for o in db.added if isinstance(o, NotificationEvent)]


def _dead_letters(db: FakeDb) -> list[NotificationDeadLetter]:
    return [o for o in db.added if isinstance(o, NotificationDeadLetter)]


async def test_success_after_retry_records_attempt_count(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    outcome, db, sleeps = await _run(
        monkeypatch, [_error("超时", retryable=True, code="TIMEOUT")]
    )

    assert outcome.status == "SUCCESS"
    assert sleeps == [1]
    event = _events(db)[0]
    assert event.delivery_status == "SUCCESS"
    assert event.retry_count == 1
    assert _dead_letters(db) == []


async def test_non_retryable_error_skips_retry_and_dead_letters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    outcome, db, sleeps = await _run(
        monkeypatch, [_error("HTTP 400", retryable=False, code="400")]
    )

    assert outcome.status == "FAILED"
    assert sleeps == []
    event = _events(db)[0]
    assert event.delivery_status == "FAILED"
    assert event.retry_count == 0
    letter = _dead_letters(db)[0]
    assert letter.retryable is False
    assert letter.reason == "HTTP 400"


async def test_retry_exhaustion_writes_retryable_dead_letter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """NOTIFY_MAX_RETRIES 次重试后放弃，死信标记可重试，退避按配置序列。"""
    outcome, db, sleeps = await _run(
        monkeypatch,
        [_error(f"HTTP 502 #{i}", retryable=True) for i in range(5)],
    )

    assert outcome.status == "FAILED"
    # 4 次重试 = 4 次 sleep；退避序列用完最后一个值后重复最后一个。
    assert sleeps == [1, 3, 10, 30]
    event = _events(db)[0]
    assert event.retry_count == 4
    assert event.delivery_status == "FAILED"
    letter = _dead_letters(db)[0]
    assert letter.retryable is True
    assert letter.notification_event_id == event.notification_event_id
