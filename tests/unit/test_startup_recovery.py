"""关机恢复前置补数的单元测试（PRD 20.2 第 12 条 / 14.3）。"""

from __future__ import annotations

import argparse
from types import SimpleNamespace
from typing import Any

import pytest

from aicrypto.services import startup_recovery as sr
from aicrypto.services.startup_recovery import (
    DEFAULT_RECOVERY_DAYS,
    build_recovery_args,
    run_startup_recovery,
    should_recover,
)


def _settings(**overrides: Any) -> SimpleNamespace:
    base = {
        "MARKET_SYMBOLS": "BTCUSDT,ETHUSDT",
        "MARKET_TYPES": "SPOT,USDM_FUTURES",
        "MARKET_TIMEFRAMES": "5m,15m,1h,4h",
    }
    base.update(overrides)
    return SimpleNamespace(**base)


class TestShouldRecover:
    def test_no_due_window_skips_recovery(self) -> None:
        # 大多数 tick 没有任务到期：不应发起任何币安请求
        assert should_recover(due_window_count=0) is False

    def test_due_window_triggers_recovery(self) -> None:
        assert should_recover(due_window_count=1) is True


class TestBuildRecoveryArgs:
    def test_covers_all_configured_symbols_and_timeframes(self) -> None:
        args = build_recovery_args(_settings())
        assert args.symbols == "BTCUSDT,ETHUSDT"
        assert args.market_types == "SPOT,USDM_FUTURES"
        assert args.timeframes == "5m,15m,1h,4h"

    def test_defaults_to_one_day_and_not_dry_run(self) -> None:
        args = build_recovery_args(_settings())
        assert args.days == DEFAULT_RECOVERY_DAYS == 1
        assert args.dry_run is False


class TestRunStartupRecovery:
    def test_skipped_when_no_due_window(self, monkeypatch: pytest.MonkeyPatch) -> None:
        loaded: list[bool] = []

        def loader() -> Any:
            loaded.append(True)
            return lambda a, s: 0

        monkeypatch.setattr(sr, "_load_backfill_run", loader)

        outcome = run_startup_recovery(_settings(), due_window_count=0)

        assert outcome.attempted is False
        assert outcome.degraded is False
        # 反向探针：无到期窗口时连补数脚本都不加载
        assert loaded == []

    def test_success_is_not_degraded(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(sr, "_load_backfill_run", lambda: lambda a, s: 0)

        outcome = run_startup_recovery(_settings(), due_window_count=2)

        assert outcome.attempted is True
        assert outcome.degraded is False

    def test_partial_failure_marks_degraded_but_does_not_raise(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # backfill 返回非零（部分标的失败）：降级，但分析仍应继续
        monkeypatch.setattr(sr, "_load_backfill_run", lambda: lambda a, s: 1)

        outcome = run_startup_recovery(_settings(), due_window_count=1)

        assert outcome.degraded is True
        assert outcome.exit_code == 1

    def test_exception_is_swallowed_and_marked_degraded(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # 行情网络故障不得阻断分析入队
        def boom(a: argparse.Namespace, s: Any) -> int:
            raise ConnectionError("binance unreachable")

        monkeypatch.setattr(sr, "_load_backfill_run", lambda: boom)

        outcome = run_startup_recovery(_settings(), due_window_count=1)

        assert outcome.attempted is True
        assert outcome.degraded is True
