"""账户级配额的 Redis 原子扣减（PRD 22.4.4.2）。

需要可用的 Redis，通过环境变量 ``QUOTA_TEST_REDIS_URL`` 指定，例如
``redis://127.0.0.1:16379/15``。未设置或连不上则跳过。

验证点：
- 额度内逐条放行，超额后拒绝；
- 同一事件重复调用不重复扣减（幂等标记）；
- 并发场景下放行数不超过额度（Lua 原子性）。
"""

from __future__ import annotations

import asyncio
import datetime as dt
import os
import uuid

import pytest
from redis.asyncio import Redis

from aicrypto.infrastructure.quota_state import try_charge, used_today

pytestmark = pytest.mark.asyncio

NOW = dt.datetime(2026, 11, 28, 12, 0, tzinfo=dt.UTC)


@pytest.fixture
async def redis_client():
    url = os.getenv("QUOTA_TEST_REDIS_URL")
    if not url:
        pytest.skip("设置 QUOTA_TEST_REDIS_URL 以执行配额 Redis 集成测试")
    client = Redis.from_url(url)
    try:
        await client.ping()
    except Exception:
        await client.aclose()
        pytest.skip("Redis 不可达")
    try:
        yield client
    finally:
        await client.aclose()


async def _clean(client: Redis) -> None:
    from aicrypto.domain.anomaly.quota import daily_quota_redis_key

    await client.delete(daily_quota_redis_key(NOW))


async def test_charges_up_to_limit_then_denies(redis_client: Redis) -> None:
    await _clean(redis_client)
    results = []
    for _i in range(3):
        d = await try_charge(
            redis_client,
            anomaly_event_id=f"evt_seq_{uuid.uuid4().hex}",
            severity="WARN",
            limit=2,
            now=NOW,
        )
        results.append(d.allowed)
    assert results == [True, True, False]
    assert await used_today(redis_client, now=NOW) == 2
    await _clean(redis_client)


async def test_same_event_charged_once(redis_client: Redis) -> None:
    await _clean(redis_client)
    event_id = f"evt_dup_{uuid.uuid4().hex}"
    for _ in range(3):
        await try_charge(
            redis_client, anomaly_event_id=event_id, severity="WARN", limit=10, now=NOW
        )
    assert await used_today(redis_client, now=NOW) == 1
    await _clean(redis_client)


async def test_critical_never_touches_counter(redis_client: Redis) -> None:
    await _clean(redis_client)
    d = await try_charge(
        redis_client,
        anomaly_event_id=f"evt_c_{uuid.uuid4().hex}",
        severity="CRITICAL",
        limit=0,
        now=NOW,
    )
    assert d.allowed
    assert await used_today(redis_client, now=NOW) == 0
    await _clean(redis_client)


async def test_concurrent_charges_never_exceed_limit(redis_client: Redis) -> None:
    await _clean(redis_client)
    limit = 5
    decisions = await asyncio.gather(
        *(
            try_charge(
                redis_client,
                anomaly_event_id=f"evt_race_{uuid.uuid4().hex}",
                severity="WARN",
                limit=limit,
                now=NOW,
            )
            for _ in range(30)
        )
    )
    allowed = sum(1 for d in decisions if d.allowed)
    assert allowed == limit
    assert await used_today(redis_client, now=NOW) == limit
    await _clean(redis_client)
