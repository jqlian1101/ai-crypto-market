"""关机恢复：调度 tick 入队分析前，先补齐行情数据（PRD 20.2 第 12 条，14.3）。

**原则**：先补数据，再生成分析。本地电脑关机或断网期间无法采集，
恢复后若直接分析，会把缺失时段当作「无事件」（PRD 14.3 明令禁止）。

**设计要点**

1. **仅在有到期窗口时补数**：每分钟的 tick 大多没有任务到期，
   避免无谓的币安 REST 调用（PRD 27.2 限流预算）。
2. **幂等**：补数复用 ``scripts/backfill_market.py`` 的 ``run``，
   主键 upsert，重复执行只覆盖同样的已收盘 K 线。
3. **失败降级而非阻断**：补数失败时仍允许分析入队，但返回结果中
   标记 ``degraded=True``，由调用方记入日志；不因网络问题让整个分析停摆。
4. **只补已收盘 K 线**：沿用 backfill 的规则（29.5.1），未收盘不落库。
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import dataclass

from aicrypto.config.settings import Settings

#: 关机恢复默认回补的天数。关机缺口通常远小于 7 天，取 1 天控制每 tick 成本。
DEFAULT_RECOVERY_DAYS = 1


@dataclass(frozen=True)
class RecoveryOutcome:
    """一次前置补数的结果。"""

    attempted: bool
    degraded: bool
    exit_code: int


def should_recover(*, due_window_count: int) -> bool:
    """本 tick 是否需要先补数：有到期窗口才补，无到期窗口跳过。"""
    return due_window_count > 0


def build_recovery_args(
    settings: Settings, *, days: int = DEFAULT_RECOVERY_DAYS
) -> argparse.Namespace:
    """构造与 ``backfill_market`` 命令行一致的参数，范围取全部配置的标的与周期。"""
    return argparse.Namespace(
        symbols=settings.MARKET_SYMBOLS,
        market_types=settings.MARKET_TYPES,
        timeframes=settings.MARKET_TIMEFRAMES,
        days=days,
        dry_run=False,
    )


def _load_backfill_run() -> Callable[[argparse.Namespace, Settings], int]:
    """按文件路径加载 ``scripts/backfill_market.py`` 的 ``run``。

    ``scripts/`` 不是包，无法 ``import``；与 ``scheduler_daemon._run_tick`` 同一做法。
    延迟加载：补数依赖 httpx 与行情解析，只在真正需要时才加载。
    """
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[3] / "scripts" / "backfill_market.py"
    spec = importlib.util.spec_from_file_location("backfill_market_recovery", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载补数脚本: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.run


def run_startup_recovery(
    settings: Settings,
    *,
    due_window_count: int,
    days: int = DEFAULT_RECOVERY_DAYS,
) -> RecoveryOutcome:
    """若有到期窗口则先补数；返回是否执行、是否降级。

    补数异常一律捕获并标记降级，绝不抛出——分析入队不能被行情网络故障阻断。
    """
    if not should_recover(due_window_count=due_window_count):
        return RecoveryOutcome(attempted=False, degraded=False, exit_code=0)

    try:
        run_backfill = _load_backfill_run()
        exit_code = run_backfill(build_recovery_args(settings, days=days), settings)
    except Exception:
        return RecoveryOutcome(attempted=True, degraded=True, exit_code=1)

    return RecoveryOutcome(attempted=True, degraded=exit_code != 0, exit_code=exit_code)
