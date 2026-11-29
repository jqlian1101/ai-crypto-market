"""Agent 信息 API（P4）。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func, desc
from sqlalchemy.orm import Session

from aicrypto.api.auth import require_auth
from aicrypto.api.dependencies import RequestContext, get_request_context
from aicrypto.common.clock import now
from aicrypto.common.responses import SuccessResponse, success_payload
from aicrypto.infrastructure.database.session import get_db
from aicrypto.infrastructure.database.models.analysis import AgentRun

router = APIRouter(prefix="/agents", dependencies=[Depends(require_auth)])


@router.get("", response_model=SuccessResponse[dict])
def list_agents(
    db: Annotated[Session, Depends(get_db)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    """
    获取 Agent 列表及其统计信息。
    
    包含每个 Agent 的运行数、成功率、平均耗时等。
    """
    # 获取所有不同的 agent_name
    agent_names_stmt = select(AgentRun.agent_name).distinct()
    agent_names = db.execute(agent_names_stmt).scalars().all()
    
    items = []
    for agent_name in agent_names:
        # 统计该 Agent 的运行数据
        runs_stmt = select(AgentRun).where(AgentRun.agent_name == agent_name)
        runs = db.execute(runs_stmt).scalars().all()
        
        total_runs = len(runs)
        successful_runs = len([r for r in runs if r.status == "SUCCESS"])
        failed_runs = len([r for r in runs if r.status == "FAILED"])
        avg_duration = sum(r.duration_ms for r in runs if r.duration_ms) / total_runs if runs else 0
        
        # 获取最新的 Agent 版本信息
        latest_run = max(runs, key=lambda r: r.started_at) if runs else None
        
        item = {
            "agent_name": agent_name,
            "version": latest_run.agent_version if latest_run else "unknown",
            "model_id": latest_run.model_id if latest_run else "unknown",
            "total_runs": total_runs,
            "successful_runs": successful_runs,
            "failed_runs": failed_runs,
            "success_rate": (successful_runs / total_runs * 100) if total_runs > 0 else 0,
            "avg_duration_ms": int(avg_duration),
            "last_run_at": latest_run.started_at.isoformat() if latest_run else None,
        }
        items.append(item)
    
    # 排序并分页
    items = sorted(items, key=lambda x: x["last_run_at"] or "")[::-1]
    total = len(items)
    items = items[offset:offset + limit]
    
    return success_payload(
        {
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
        },
        request_id=ctx.request_id,
        trace_id=ctx.trace_id,
        generated_at=now(),
    )


@router.get("/{agent_name}", response_model=SuccessResponse[dict])
def get_agent_detail(
    agent_name: str,
    db: Annotated[Session, Depends(get_db)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> dict[str, Any]:
    """
    获取单个 Agent 的详情及其最近的运行记录。
    """
    # 获取该 Agent 的所有运行
    runs_stmt = select(AgentRun).where(
        AgentRun.agent_name == agent_name
    ).order_by(desc(AgentRun.started_at)).limit(limit)
    runs = db.execute(runs_stmt).scalars().all()
    
    if not runs:
        from aicrypto.common.errors import AICryptoError, ErrorCode
        raise AICryptoError(ErrorCode.NOT_FOUND, message=f"Agent {agent_name} not found")
    
    # 聚合统计
    total_runs = db.query(AgentRun).filter(AgentRun.agent_name == agent_name).count()
    successful_runs = db.query(AgentRun).filter(
        AgentRun.agent_name == agent_name,
        AgentRun.status == "SUCCESS"
    ).count()
    failed_runs = db.query(AgentRun).filter(
        AgentRun.agent_name == agent_name,
        AgentRun.status == "FAILED"
    ).count()
    
    # 计算平均耗时
    runs_with_duration = [r for r in runs if r.duration_ms]
    avg_duration = sum(r.duration_ms for r in runs_with_duration) / len(runs_with_duration) if runs_with_duration else 0
    
    latest_run = runs[0]
    
    # 转换运行记录
    run_items = []
    for run in runs:
        run_item = {
            "run_id": run.run_id,
            "status": run.status,
            "tier": run.tier,
            "started_at": run.started_at.isoformat(),
            "finished_at": run.finished_at.isoformat() if run.finished_at else None,
            "duration_ms": run.duration_ms,
            "degraded": run.degraded,
            "degraded_reason": run.degraded_reason,
        }
        run_items.append(run_item)
    
    data = {
        "agent_name": agent_name,
        "version": latest_run.agent_version,
        "model_id": latest_run.model_id,
        "prompt_version": latest_run.prompt_version,
        "time_horizon": latest_run.time_horizon,
        "statistics": {
            "total_runs": total_runs,
            "successful_runs": successful_runs,
            "failed_runs": failed_runs,
            "success_rate": (successful_runs / total_runs * 100) if total_runs > 0 else 0,
            "avg_duration_ms": int(avg_duration),
        },
        "recent_runs": run_items,
    }
    
    return success_payload(
        data,
        request_id=ctx.request_id,
        trace_id=ctx.trace_id,
        generated_at=now(),
    )
