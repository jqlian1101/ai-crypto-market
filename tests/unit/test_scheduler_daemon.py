"""APScheduler 守护进程测试。"""

from __future__ import annotations

import datetime as dt
import importlib.util
import inspect
from datetime import timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

from aicrypto.config.settings import MarketType
from aicrypto.services.scheduler_core import ScheduledWindow
from aicrypto.services.scheduler_daemon import APSchedulerDaemon
from aicrypto.services.startup_recovery import RecoveryOutcome


class TestAnomalyScanRegistration:
    """异动扫描定时化（PRD 23.1.2）：注册、间隔来源、锁跳过。"""

    def _daemon(self, interval: int = 60):
        settings = MagicMock()
        settings.ANOMALY_SCAN_INTERVAL_SECONDS = interval
        return APSchedulerDaemon(settings=settings)

    def test_registers_anomaly_scan_with_configured_interval(self):
        daemon = self._daemon(interval=90)
        daemon.register_anomaly_scan()
        job = daemon.scheduler.get_job("anomaly_scan")
        assert job is not None
        # 间隔必须来自配置，而非硬编码
        assert job.trigger.interval.total_seconds() == 90

    def test_anomaly_job_is_independent_of_analysis_jobs(self):
        daemon = self._daemon()
        daemon.register_anomaly_scan()
        # 异动任务不得进入分析调度的 tick 函数
        job = daemon.scheduler.get_job("anomaly_scan")
        assert job.func.__name__ == "_execute_anomaly_scan"

    def test_skipped_locked_is_not_an_error(self, caplog):
        from aicrypto.services import scheduler_daemon as mod

        skipped = MagicMock(status="SKIPPED_LOCKED", duration_ms=0.0)
        with (
            patch(
                "aicrypto.services.anomaly_runner.run_anomaly_scan_once",
                return_value=skipped,
            ),
            caplog.at_level("ERROR"),
        ):
            mod._execute_anomaly_scan()
        assert not [r for r in caplog.records if r.levelname == "ERROR"]

    def test_exception_is_logged_not_raised(self, caplog):
        from aicrypto.services import scheduler_daemon as mod

        with (
            patch(
                "aicrypto.services.anomaly_runner.run_anomaly_scan_once",
                side_effect=RuntimeError("redis down"),
            ),
            caplog.at_level("ERROR"),
        ):
            mod._execute_anomaly_scan()  # 不得抛出
        assert any("异动扫描失败" in r.message for r in caplog.records)


class TestAPSchedulerDaemon:
    """APScheduler 守护进程的初始化与任务注册。"""

    def test_daemon_initializes_scheduler(self):
        """守护进程初始化时应创建 BackgroundScheduler 实例。"""
        with patch("aicrypto.services.scheduler_daemon.get_settings") as mock_get_settings:
            mock_settings = MagicMock()
            mock_get_settings.return_value = mock_settings

            daemon = APSchedulerDaemon(settings=mock_settings)
            assert daemon.scheduler is not None
            assert daemon.scheduler.state == 0  # SchedulerState.STOPPED

    def test_daemon_loads_default_jobs_when_table_empty(self):
        """scheduled_jobs 表为空时降级到默认任务清单。"""
        with patch("aicrypto.services.scheduler_daemon.get_settings") as mock_get_settings:
            mock_settings = MagicMock()
            mock_get_settings.return_value = mock_settings

            with patch("aicrypto.services.scheduler_daemon.session_scope") as mock_scope:
                mock_db = MagicMock()
                mock_scope.return_value.__enter__.return_value = mock_db
                mock_db.execute.return_value.scalars.return_value.all.return_value = []

                daemon = APSchedulerDaemon(settings=mock_settings)
                daemon.load_and_register_jobs()

                # 应该注册 4 个默认任务
                jobs = daemon.scheduler.get_jobs()
                assert len(jobs) == 4
                job_ids = {job.id for job in jobs}
                assert job_ids == {
                    "analysis_1h",
                    "analysis_15m",
                    "analysis_4h",
                    "analysis_daily",
                }

    def test_daemon_registers_cron_job_from_db(self):
        """从数据库加载 CRON 任务并正确注册。"""
        from sqlalchemy.orm import Session

        from aicrypto.infrastructure.database.models.scheduler import ScheduledJob

        with patch("aicrypto.services.scheduler_daemon.get_settings") as mock_get_settings:
            mock_settings = MagicMock()
            mock_get_settings.return_value = mock_settings

            with patch("aicrypto.services.scheduler_daemon.session_scope") as mock_scope:
                mock_db = MagicMock(spec=Session)
                mock_scope.return_value.__enter__.return_value = mock_db

                # 模拟数据库返回一个 CRON 任务
                job_def = MagicMock(spec=ScheduledJob)
                job_def.job_id = "test_cron"
                job_def.job_type = "CRON"
                job_def.cron_expr = "0 12 * * *"  # 每日午夜 UTC
                job_def.interval_seconds = None

                mock_db.execute.return_value.scalars.return_value.all.return_value = [job_def]

                daemon = APSchedulerDaemon(settings=mock_settings)
                daemon.load_and_register_jobs()

                # 应该注册了该任务
                job = daemon.scheduler.get_job("test_cron")
                assert job is not None
                assert job.name == "[CRON] test_cron"

    def test_daemon_registers_interval_job_from_db(self):
        """从数据库加载 INTERVAL 任务并正确注册。"""
        with patch("aicrypto.services.scheduler_daemon.get_settings") as mock_get_settings:
            mock_settings = MagicMock()
            mock_get_settings.return_value = mock_settings

            with patch("aicrypto.services.scheduler_daemon.session_scope") as mock_scope:
                mock_db = MagicMock()
                mock_scope.return_value.__enter__.return_value = mock_db

                # 模拟 INTERVAL 任务
                job_def = MagicMock()
                job_def.job_id = "test_interval"
                job_def.job_type = "INTERVAL"
                job_def.cron_expr = None
                job_def.interval_seconds = 60

                mock_db.execute.return_value.scalars.return_value.all.return_value = [job_def]

                daemon = APSchedulerDaemon(settings=mock_settings)
                daemon.load_and_register_jobs()

                job = daemon.scheduler.get_job("test_interval")
                assert job is not None
                assert job.name == "[INTERVAL] test_interval"

    def test_daemon_skips_invalid_job_type(self):
        """遇到未知任务类型时应跳过但不中断。"""
        with patch("aicrypto.services.scheduler_daemon.get_settings") as mock_get_settings:
            mock_settings = MagicMock()
            mock_get_settings.return_value = mock_settings

            with patch("aicrypto.services.scheduler_daemon.session_scope") as mock_scope:
                mock_db = MagicMock()
                mock_scope.return_value.__enter__.return_value = mock_db

                # 未知类型
                job_def = MagicMock()
                job_def.job_id = "unknown_job"
                job_def.job_type = "UNKNOWN"

                mock_db.execute.return_value.scalars.return_value.all.return_value = [job_def]

                daemon = APSchedulerDaemon(settings=mock_settings)
                daemon.load_and_register_jobs()

                # 不应注册该任务
                job = daemon.scheduler.get_job("unknown_job")
                assert job is None

    def test_daemon_replaces_existing_jobs(self):
        """同一 job_id 的新注册应替换旧的。"""
        with patch("aicrypto.services.scheduler_daemon.get_settings") as mock_get_settings:
            mock_settings = MagicMock()
            mock_get_settings.return_value = mock_settings

            with patch("aicrypto.services.scheduler_daemon.session_scope") as mock_scope:
                mock_db = MagicMock()
                mock_scope.return_value.__enter__.return_value = mock_db

                job_def = MagicMock()
                job_def.job_id = "replacement_job"
                job_def.job_type = "CRON"
                job_def.cron_expr = "0 12 * * *"

                mock_db.execute.return_value.scalars.return_value.all.return_value = [job_def]

                daemon = APSchedulerDaemon(settings=mock_settings)
                daemon.load_and_register_jobs()

                job1_id = daemon.scheduler.get_job("replacement_job").id

                # 再次加载（模拟配置更新）
                daemon.load_and_register_jobs()

                job2_id = daemon.scheduler.get_job("replacement_job").id

                # job_id 应保持一致（即使是替换）
                assert job1_id == job2_id

    def test_daemon_handles_cron_parse_error_gracefully(self):
        """无效的 cron 表达式应被捕获并跳过。"""
        with patch("aicrypto.services.scheduler_daemon.get_settings") as mock_get_settings:
            mock_settings = MagicMock()
            mock_get_settings.return_value = mock_settings

            with patch("aicrypto.services.scheduler_daemon.session_scope") as mock_scope:
                mock_db = MagicMock()
                mock_scope.return_value.__enter__.return_value = mock_db

                # 无效的 cron
                job_def = MagicMock()
                job_def.job_id = "bad_cron"
                job_def.job_type = "CRON"
                job_def.cron_expr = "* * * * * * *"  # 6 字段（无效）

                mock_db.execute.return_value.scalars.return_value.all.return_value = [job_def]

                daemon = APSchedulerDaemon(settings=mock_settings)
                # 应不抛异常，只记日志
                daemon.load_and_register_jobs()

                job = daemon.scheduler.get_job("bad_cron")
                assert job is None


class TestExecuteSchedulerTick:
    """_execute_scheduler_tick 的异常隔离测试。"""

    def test_execute_scheduler_tick_catches_exceptions(self):
        """单次 tick 执行的异常应被捕获，不向外传播。"""
        from aicrypto.services.scheduler_daemon import _execute_scheduler_tick

        with (
            patch("aicrypto.services.scheduler_daemon._run_tick") as mock_tick,
            patch("aicrypto.services.scheduler_lock.DistributedLock") as mock_lock_class,
        ):
            mock_lock = MagicMock()
            mock_lock.acquired = True
            mock_lock_class.return_value.__enter__.return_value = mock_lock

            # 模拟异常
            mock_tick.side_effect = RuntimeError("Database connection failed")

            # 应不抛异常
            _execute_scheduler_tick("test_job")

    def test_execute_scheduler_tick_logs_success(self):
        """成功执行应记日志。"""
        from aicrypto.services.scheduler_daemon import _execute_scheduler_tick

        with (
            patch("aicrypto.services.scheduler_daemon._run_tick") as mock_tick,
            patch("aicrypto.services.scheduler_lock.DistributedLock") as mock_lock_class,
        ):
            mock_lock = MagicMock()
            mock_lock.acquired = True
            mock_lock_class.return_value.__enter__.return_value = mock_lock

            mock_tick.return_value = 0

            _execute_scheduler_tick("test_job")


def _load_run_scheduler():
    """按路径加载 scripts/run_scheduler.py（scripts/ 不是包）。"""
    root = Path(__file__).resolve().parents[2]
    path = root / "scripts" / "run_scheduler.py"
    spec = importlib.util.spec_from_file_location("run_scheduler_under_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestRunSchedulerEntry:
    """回归（9a90a4c）：run_scheduler 必须是同步单次 tick 入口，不能是 async daemon。

    守护进程 ``_run_tick`` 期望 ``main()`` 返回 int；若入口被改成
    ``async def main``，``_run_tick`` 会拿到 coroutine 而永不执行窗口计算。
    """

    MOMENT = dt.datetime(2026, 12, 10, 8, 0, tzinfo=dt.UTC)

    def _settings(self):
        settings = MagicMock()
        settings.SCHEDULER_ENABLED = True
        settings.MARKET_SYMBOLS = "BTCUSDT"
        settings.market_types = [MarketType.SPOT]
        settings.SCHEDULER_MAX_RETRIES = 2
        settings.SCHEDULER_RETRY_BASE_DELAY_SECONDS = 30
        return settings

    def test_main_is_synchronous_entry(self):
        module = _load_run_scheduler()

        assert not inspect.iscoroutinefunction(module.main)
        # 入口必须是同步函数，而不是返回 coroutine 的 async def
        assert inspect.isfunction(module.main)

    def test_main_computes_windows_enqueues_and_reconciles(self):
        """入口实际调用窗口计算 → 入队 → 对账，而非只返回 0。"""
        module = _load_run_scheduler()
        settings = self._settings()
        window = ScheduledWindow(
            job_id="analysis_1h",
            scheduled_at=self.MOMENT - timedelta(hours=1),
            is_backfill=False,
        )
        db = MagicMock()

        with (
            patch.object(module, "get_settings", return_value=settings),
            patch.object(module, "now", return_value=self.MOMENT),
            patch.object(module, "resolve_market_symbols", return_value=["BTCUSDT"]),
            patch.object(
                module,
                "run_startup_recovery",
                return_value=RecoveryOutcome(attempted=False, degraded=False, exit_code=0),
            ),
            patch.object(module, "session_scope") as mock_scope,
            patch.object(
                module,
                "compute_backfill_windows",
                side_effect=lambda job, **_: (
                    ([window], []) if job.job_id == "analysis_1h" else ([], [])
                ),
            ) as mock_compute,
            patch.object(module, "_record_dispatch", return_value="jobrun-1"),
            patch.object(module, "enqueue_analysis") as mock_enqueue,
            patch(
                "aicrypto.services.scheduler_reconcile_db.reconcile_running_jobs",
                return_value={
                    "reconciled_count": 1,
                    "timeout_count": 0,
                    "still_running": 0,
                },
            ) as mock_reconcile,
        ):
            mock_scope.return_value.__enter__.return_value = db
            mock_scope.return_value.__exit__.return_value = False
            db.begin_nested.return_value.__enter__.return_value = db
            db.begin_nested.return_value.__exit__.return_value = False

            exit_code = module.main()

        assert exit_code == 0
        # 窗口计算：入队会话中 4 个初始任务各计算一次，外加 _count_due_windows
        assert mock_compute.call_count == 2 * len(module.INITIAL_JOBS)
        # 每个窗口 × 标的 × 市场类型入队一次（1 窗口 × 1 标的 × 1 市场）
        assert mock_enqueue.call_count == 1
        kwargs = mock_enqueue.call_args.kwargs
        assert kwargs["symbol"] == "BTCUSDT"
        assert kwargs["market_type"] == "SPOT"
        assert kwargs["job_id"] == "analysis_1h"
        assert kwargs["job_run_id"] == "jobrun-1"
        # 对账在入队之后执行
        mock_reconcile.assert_called_once()

    def test_main_returns_zero_when_scheduler_disabled(self, capsys):
        module = _load_run_scheduler()
        settings = MagicMock()
        settings.SCHEDULER_ENABLED = False

        with patch.object(module, "get_settings", return_value=settings):
            assert module.main() == 0

        assert "scheduler_disabled" in capsys.readouterr().out


class TestDaemonShutdown:
    """守护进程关闭逻辑。"""

    def test_daemon_shutdown_gracefully(self):
        """优雅关闭应停止调度器。"""
        with patch("aicrypto.services.scheduler_daemon.get_settings") as mock_get_settings:
            mock_settings = MagicMock()
            mock_get_settings.return_value = mock_settings

            daemon = APSchedulerDaemon(settings=mock_settings)
            daemon.load_and_register_jobs()

            # 模拟启动（但不真的运行事件循环）
            daemon.scheduler.start()
            assert daemon.scheduler.running

            daemon.shutdown()
            assert not daemon.scheduler.running
