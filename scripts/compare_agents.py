"""单 Agent vs 多 Agent 配对对照实验（小样本）。

对同一批**冻结快照**分别跑：
- 单 Agent：``analysis_worker.generate_report``
- 多 Agent：``multi_agent_runner.run_multi_agent_analysis``

**隔离原则**：两条路径都会写库（报告 / agent_runs / 计量）。
本脚本把每个快照的两条路径都放在**同一个回滚事务**里执行，
计量改为经回调收集到内存，**结束时统一 rollback**——
不写入生产的成本账本与分析记录。

用法::

    .venv\\Scripts\\python.exe scripts\\compare_agents.py --limit 5
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import select, text

from aicrypto.config.settings import get_settings
from aicrypto.domain.analysis.agent_output import ModelTier
from aicrypto.infrastructure.database.models.analysis import MarketSnapshotRecord
from aicrypto.infrastructure.database.session import session_scope
from aicrypto.services.analysis_worker import _record_attempt, generate_report
from aicrypto.services.multi_agent_report import master_to_report_content
from aicrypto.services.multi_agent_runner import run_multi_agent_analysis

OUT_DIR = Path("docs") / "experiments"


@dataclass
class PathResult:
    ok: bool
    latency_ms: int
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    bias: str | None = None
    evidence_count: int | None = None
    error: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class PairResult:
    snapshot_id: str
    as_of: str
    single: PathResult
    multi: PathResult
    verdict_match: bool | None


def _load_snapshots(db: Any, limit: int) -> list[dict[str, Any]]:
    """取最近的冻结快照，还原为 ``build_snapshot`` 同构的输入字典。

    ``build_snapshot`` 返回 ``{snapshot_id, symbol, as_of, available_as_of, **content}``，
    而落库的 ``content`` 正是其中的 ``**content`` 部分，因此可无损还原。
    """
    rows = db.scalars(
        select(MarketSnapshotRecord)
        .where(MarketSnapshotRecord.market_type == "USDM_FUTURES")
        .order_by(MarketSnapshotRecord.as_of.desc())
        .limit(limit)
    ).all()
    snapshots: list[dict[str, Any]] = []
    for row in rows:
        content = row.content if isinstance(row.content, dict) else json.loads(row.content)
        snapshots.append(
            {
                "snapshot_id": row.snapshot_id,
                "symbol": row.symbol,
                "as_of": row.as_of.isoformat(),
                "available_as_of": row.available_as_of.isoformat()
                if row.available_as_of
                else row.as_of.isoformat(),
                **content,
            }
        )
    return snapshots


def _sum_cost_since(db: Any, since: dt.datetime) -> tuple[int, int, float, int]:
    """从**同一事务**里读本次运行新写入的成本记录（权威来源）。

    ``record_attempt`` 的 kwargs 里并不含 ``cost_usd``——成本是在
    ``record_model_run`` 内部按定价算出的，所以必须从 ``llm_cost_records`` 读，
    而不是从回调参数里推算（否则会把成本系统性地记成 0）。

    **必须先 flush**：``sessionmaker`` 配置了 ``autoflush=False``，
    pending 的计量对象不会被 SELECT 自动刷入，直接查会读到 0。
    flush 仍在同一事务内，结束时统一 rollback，不会落库。
    """
    db.flush()
    row = db.execute(
        text(
            "SELECT COALESCE(SUM(input_tokens),0), COALESCE(SUM(output_tokens),0), "
            "COALESCE(SUM(estimated_cost_usd),0), COUNT(*) "
            "FROM llm_cost_records WHERE created_at >= :since"
        ),
        {"since": since},
    ).one()
    return int(row[0]), int(row[1]), float(row[2]), int(row[3])


def run_single(db: Any, snapshot: dict[str, Any], settings: Any) -> PathResult:
    since = dt.datetime.now(dt.timezone.utc)
    started = time.perf_counter()
    try:
        content, _model_id, _pv = generate_report(
            snapshot,
            settings,
            db=db,
            tier=ModelTier.TIER_STANDARD,
            commit_metering=False,
        )
    except Exception as exc:  # noqa: BLE001 - 实验需要记录失败原因
        return PathResult(
            ok=False,
            latency_ms=int((time.perf_counter() - started) * 1000),
            error=f"{type(exc).__name__}: {exc}",
        )
    latency = int((time.perf_counter() - started) * 1000)
    inp, out, cost, _n = _sum_cost_since(db, since)
    return PathResult(
        ok=True,
        latency_ms=latency,
        input_tokens=inp,
        output_tokens=out,
        cost_usd=cost,
        bias=_norm_bias(getattr(content, "market_bias", None)),
        evidence_count=_count(getattr(content, "evidence", None)),
    )


def run_multi(db: Any, meter_db: Any, snapshot: dict[str, Any], settings: Any) -> PathResult:
    since = dt.datetime.now(dt.timezone.utc)
    started = time.perf_counter()
    try:
        outcome = run_multi_agent_analysis(
            snapshot=snapshot,
            settings=settings,
            db=db,
            analysis_id=f"exp_{uuid.uuid4().hex[:12]}",
            meter_db=meter_db,
            record_attempt=_record_attempt,
            commit_metering=False,
            requested_tier=ModelTier.TIER_STANDARD,
        )
    except Exception as exc:  # noqa: BLE001
        return PathResult(
            ok=False,
            latency_ms=int((time.perf_counter() - started) * 1000),
            error=f"{type(exc).__name__}: {exc}",
        )
    latency = int((time.perf_counter() - started) * 1000)
    master = outcome.master_result
    # Master 的产出是 AgentOutput，需经 master_to_report_content 转为与单 Agent
    # 同构的 AnalysisReportContent，才能用同一把 market_bias 尺子比较。
    content = None
    if master is not None and master.output is not None:
        content = master_to_report_content(
            master.output, missing_agents=list(outcome.missing_agents)
        )
    inp, out, cost, _n = _sum_cost_since(db, since)
    return PathResult(
        ok=content is not None,
        latency_ms=latency,
        input_tokens=inp,
        output_tokens=out,
        cost_usd=cost,
        bias=_norm_bias(getattr(content, "market_bias", None)),
        evidence_count=_count(getattr(content, "evidence", None)),
        extra={
            "effective_tier": str(outcome.effective_tier) if outcome.effective_tier else None,
            "master_summary": (
                (getattr(master.output, "summary", None) or "")[:300] if master and master.output else None
            ),
            "degraded_reason": outcome.degraded_reason,
            "missing_agents": list(outcome.missing_agents),
            "conflicts": len(outcome.conflicts),
        },
    )


def _norm_bias(value: Any) -> str | None:
    """方向标签归一化，用于两条路径的判定比对。"""
    if value is None:
        return None
    text = str(value).strip().lower()
    return text or None


def _count(value: Any) -> int | None:
    try:
        return len(value) if value is not None else None
    except TypeError:
        return None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args()

    settings = get_settings()
    pairs: list[PairResult] = []

    # 整个实验包在一个事务里，结束统一回滚：不污染生产账本。
    with session_scope(settings) as db:
        snapshots = _load_snapshots(db, args.limit)
        for snap in snapshots:
            single = run_single(db, snap, settings)
            multi = run_multi(db, db, snap, settings)
            match = (
                single.bias == multi.bias
                if single.ok and multi.ok and single.bias and multi.bias
                else None
            )
            pairs.append(
                PairResult(
                    snapshot_id=str(snap.get("snapshot_id")),
                    as_of=str(snap.get("as_of")),
                    single=single,
                    multi=multi,
                    verdict_match=match,
                )
            )
        # 回滚：实验产生的报告 / agent_runs / 计量全部撤销
        db.rollback()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_path = OUT_DIR / f"agent_compare_{stamp}.json"
    out_path.write_text(
        json.dumps([asdict(p) for p in pairs], ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    print(f"wrote {out_path} ({len(pairs)} pairs)")


if __name__ == "__main__":
    main()
