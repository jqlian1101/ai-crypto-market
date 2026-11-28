"""账户级每日配额的 Redis 适配器（PRD 22.4.4.2）。

``try_charge`` 用一段 Lua 脚本原子完成「读取已用 → 判定 → 扣减 → 写幂等标记」，
避免并发投递时两个进程同时读到 ``used = limit - 1`` 而双双放行（超扣）。

- CRITICAL 与已扣过的事件不进入脚本，直接放行（与 domain 层口径一致）；
- 计数键 TTL 设为 2 天，覆盖跨 UTC 日边界的延迟读取，不依赖精确过期。
"""

from __future__ import annotations

import datetime as dt

from redis.asyncio import Redis

from aicrypto.domain.anomaly.quota import (
    QuotaDecision,
    daily_quota_redis_key,
    decide_quota,
    quota_charge_marker_key,
)

COUNTER_TTL_SECONDS = 2 * 24 * 3600

# KEYS[1] 计数键，KEYS[2] 幂等标记键；ARGV[1] 额度，ARGV[2] TTL。
# 返回 1 = 放行（已扣或新扣），0 = 超限未扣。
_CHARGE_LUA = """
local marker = redis.call('GET', KEYS[2])
if marker then
    return 1
end
local used = tonumber(redis.call('GET', KEYS[1]) or '0')
if used >= tonumber(ARGV[1]) then
    return 0
end
redis.call('INCR', KEYS[1])
redis.call('EXPIRE', KEYS[1], ARGV[2])
redis.call('SET', KEYS[2], '1', 'EX', ARGV[2])
return 1
"""


async def try_charge(
    client: Redis,
    *,
    anomaly_event_id: str,
    severity: str,
    limit: int,
    now: dt.datetime,
) -> QuotaDecision:
    """尝试为一条投递占用账户级额度。

    CRITICAL 直接放行且不写任何键。其余情形经 Lua 原子判定并扣减。
    """
    if severity == "CRITICAL":
        return decide_quota(severity=severity, used=0, limit=limit, already_charged=False)

    counter_key = daily_quota_redis_key(now)
    marker_key = quota_charge_marker_key(anomaly_event_id)
    allowed = await client.eval(
        _CHARGE_LUA,
        2,
        counter_key,
        marker_key,
        str(limit),
        str(COUNTER_TTL_SECONDS),
    )
    if int(allowed) == 1:
        # 脚本内已区分「新扣」与「已扣」，这里统一报告为放行。
        return QuotaDecision(True, "OK")
    return QuotaDecision(False, "QUOTA_EXCEEDED")


async def used_today(client: Redis, *, now: dt.datetime) -> int:
    raw = await client.get(daily_quota_redis_key(now))
    return int(raw) if raw is not None else 0


__all__ = ["COUNTER_TTL_SECONDS", "try_charge", "used_today"]
