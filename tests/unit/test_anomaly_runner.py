"""异动扫描单次执行入口的锁语义回归测试。

覆盖 L-40 遗留项：``SCHEDULER_LOCK_MODE`` 默认 ``postgres_advisory`` 时
``run_anomaly_scan_once`` 不得抛出 ``NotImplementedError``，而是与调度层
共用 ``DistributedLock``：

- 默认模式下正常执行；
- 锁被占用时返回 ``SKIPPED_LOCKED`` 且不进入扫描；
- 扫描异常时锁仍被释放，advisory 连接被关闭；
- Redis 只承载去重/冷却状态，不再作为第二把锁；
- 异步 Redis 客户端在成功与异常路径下都被关闭。

全部使用 mock，不访问真实网络、数据库或 Redis。
"""

from __future__ import annotations

import asyncio
import datetime as dt
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from aicrypto.config.settings import LockMode, Settings
from aicrypto.services import anomaly_runner
from aicrypto.services.anomaly_scan import ScanOutcome
from aicrypto.services.scheduler_lock import LockToken


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "DATABASE_URL": "postgresql+psycopg://user:pass@localhost:5432/aicrypto",
        "REDIS_URL": "redis://localhost:6379/0",
        "AUTH_ENABLED": False,
    }
    values.update(overrides)
    return Settings(**values)


def _token() -> LockToken:
    acquired = dt.datetime(2026, 12, 10, 8, 0, tzinfo=dt.UTC)
    return LockToken(
        lock_id="12345",
        owner_id="owner",
        acquired_at=acquired,
        expires_at=acquired + dt.timedelta(seconds=120),
    )


def _completed() -> anomaly_runner.RunResult:
    return anomaly_runner.RunResult(
        status="COMPLETE", outcomes=[ScanOutcome(symbol="BTCUSDT")], duration_ms=1.0
    )


class TestLockMode:
    """``run_anomaly_scan_once`` 的锁模式语义。"""

    def test_default_mode_runs_without_not_implemented(self):
        """默认 SCHEDULER_LOCK_MODE=postgres_advisory 时必须能执行。"""
        settings = _settings()
        assert settings.SCHEDULER_LOCK_MODE == LockMode.POSTGRES_ADVISORY

        conn = MagicMock()
        engine = MagicMock()
        engine.connect.return_value = conn
        run_once = AsyncMock(return_value=_completed())

        with (
            patch(
                "aicrypto.infrastructure.database.session.get_engine",
                return_value=engine,
            ),
            patch(
                "aicrypto.services.scheduler_lock.PostgresAdvisoryLock.acquire",
                return_value=_token(),
            ) as acquire,
            patch(
                "aicrypto.services.scheduler_lock.PostgresAdvisoryLock.release",
                return_value=True,
            ) as release,
            patch.object(anomaly_runner, "_run_once_async", run_once),
        ):
            result = anomaly_runner.run_anomaly_scan_once(["BTCUSDT"], settings=settings)

        assert result.status == "COMPLETE"
        # 锁资源与调度层同口径：job_id 为 anomaly_scan。
        assert acquire.call_args.args[0] == anomaly_runner.LOCK_KEY
        release.assert_called_once()
        # advisory 连接在退出时被关闭，锁不会残留在连接池。
        conn.invalidate.assert_called_once()
        conn.close.assert_called_once()

    def test_lock_held_skips_scan(self):
        """锁被占用：返回 SKIPPED_LOCKED，不扫描、不投递。"""
        settings = _settings()
        conn = MagicMock()
        engine = MagicMock()
        engine.connect.return_value = conn
        run_once = AsyncMock(return_value=_completed())

        with (
            patch(
                "aicrypto.infrastructure.database.session.get_engine",
                return_value=engine,
            ),
            patch(
                "aicrypto.services.scheduler_lock.PostgresAdvisoryLock.acquire",
                return_value=None,
            ),
            patch.object(anomaly_runner, "_run_once_async", run_once),
        ):
            result = anomaly_runner.run_anomaly_scan_once(["BTCUSDT"], settings=settings)

        assert result.status == "SKIPPED_LOCKED"
        run_once.assert_not_called()
        conn.invalidate.assert_called_once()
        conn.close.assert_called_once()

    def test_exception_releases_lock(self):
        """扫描异常：锁仍释放、连接仍关闭，异常继续向上传播。"""
        settings = _settings()
        conn = MagicMock()
        engine = MagicMock()
        engine.connect.return_value = conn
        run_once = AsyncMock(side_effect=RuntimeError("scan failed"))

        with (
            patch(
                "aicrypto.infrastructure.database.session.get_engine",
                return_value=engine,
            ),
            patch(
                "aicrypto.services.scheduler_lock.PostgresAdvisoryLock.acquire",
                return_value=_token(),
            ),
            patch(
                "aicrypto.services.scheduler_lock.PostgresAdvisoryLock.release",
                return_value=True,
            ) as release,
            patch.object(anomaly_runner, "_run_once_async", run_once),
            pytest.raises(RuntimeError, match="scan failed"),
        ):
            anomaly_runner.run_anomaly_scan_once(["BTCUSDT"], settings=settings)

        release.assert_called_once()
        conn.invalidate.assert_called_once()
        conn.close.assert_called_once()

    def test_local_mode_uses_local_lock(self):
        """local 模式走 LocalLock：不加 advisory 连接，直接执行。"""
        settings = _settings(SCHEDULER_LOCK_MODE="local")
        run_once = AsyncMock(return_value=_completed())

        with (
            patch("aicrypto.infrastructure.database.session.get_engine") as get_engine,
            patch.object(anomaly_runner, "_run_once_async", run_once),
        ):
            result = anomaly_runner.run_anomaly_scan_once(["BTCUSDT"], settings=settings)

        assert result.status == "COMPLETE"
        get_engine.assert_not_called()


class TestRedisUsage:
    """Redis 只承载去重/冷却与投递，不再作为第二把锁。"""

    def test_run_with_client_does_not_take_redis_lock(self):
        redis = MagicMock()
        settings = _settings()
        db = MagicMock()
        scope = MagicMock()
        scope.return_value.__enter__.return_value = db

        rule_config = MagicMock()
        rule_config.disabled_rules = []
        rule_config.derivatives.oi_window_seconds = 3600
        rule_config.derivatives.funding_stale_seconds = 120.0

        with (
            patch.object(anomaly_runner, "load_anomaly_rule_config", return_value=rule_config),
            patch.object(anomaly_runner, "load_derivatives_thresholds", return_value=MagicMock()),
            patch.object(anomaly_runner, "session_scope", scope),
            patch.object(anomaly_runner, "ensure_rule_version"),
            patch.object(anomaly_runner, "load_derivatives_inputs", return_value=None),
            patch.object(
                anomaly_runner,
                "scan_symbol",
                return_value=ScanOutcome(symbol="BTCUSDT"),
            ),
            patch.object(anomaly_runner, "enqueue_critical_analyses"),
            patch.object(
                anomaly_runner,
                "load_last_fired",
                AsyncMock(return_value={"BTCUSDT:PRICE_PCT_5M": dt.datetime.now(dt.UTC)}),
            ) as load_last_fired,
            patch.object(
                anomaly_runner,
                "deliver_pending_anomalies",
                AsyncMock(return_value={}),
            ),
        ):
            result = asyncio.run(anomaly_runner._run_with_client(["BTCUSDT"], settings, redis))

        assert result.status == "COMPLETE"
        # 冷却状态仍从 Redis 读取（去重冷却链路保留）。
        load_last_fired.assert_awaited_once()
        # 不再有第二把锁：既不 SET NX 也不删除 lock 键。
        redis.set.assert_not_called()
        redis.delete.assert_not_called()


class TestRedisClientLifecycle:
    """每次运行独立创建并关闭 Redis 客户端（asyncio.run 后事件循环关闭）。"""

    def test_client_closed_on_success(self):
        redis = AsyncMock()
        with (
            patch.object(anomaly_runner.Redis, "from_url", return_value=redis),
            patch.object(
                anomaly_runner,
                "_run_with_client",
                AsyncMock(return_value=_completed()),
            ),
        ):
            result = asyncio.run(anomaly_runner._run_once_async(["BTCUSDT"], _settings()))

        assert result.status == "COMPLETE"
        redis.aclose.assert_awaited_once()

    def test_client_closed_on_error(self):
        redis = AsyncMock()
        with (
            patch.object(anomaly_runner.Redis, "from_url", return_value=redis),
            patch.object(
                anomaly_runner,
                "_run_with_client",
                AsyncMock(side_effect=RuntimeError("boom")),
            ),
            pytest.raises(RuntimeError, match="boom"),
        ):
            asyncio.run(anomaly_runner._run_once_async(["BTCUSDT"], _settings()))

        redis.aclose.assert_awaited_once()
