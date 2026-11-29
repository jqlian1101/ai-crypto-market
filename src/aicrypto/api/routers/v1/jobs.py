"""任务运行记录 API（P5）。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, desc
from sqlalchemy.orm import Session

from aicrypto.api.auth import require_auth
from aicrypto.api.dependencies import RequestContext, get_request_context
from aicrypto.common.clock import now
from aicrypto.common.responses import SuccessResponse, success_payload
from aicrypto.infrastructure.database.session import get_db
from aicrypto.infrastructure.database.models.scheduler import JobRun

router = APIRouter(prefix="/jobs/runs", dependencies=[Depends(require_auth)])


@router.get("", response_model=SuccessResponse[dict])
def list_job_runs(
    db: Annotated[Session, Depends(get_db)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
    job_id: Annotated[str | None, Query(max_length=64)] = None,
    status: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    """
    获取任务运行记录列表。
    
    支持按任务ID、状态筛选。
    """
    stmt = select(JobRun).order_by(desc(JobRun.started_at))
    
    if job_id:
        stmt = stmt.where(JobRun.job_id == job_id)
    if status:
        stmt = stmt.where(JobRun.status == status)
    
    # 总数
    total = db.query(JobRun).count()
    if job_id:
        total = db.query(JobRun).filter(JobRun.job_id == job_id).count()
    if status:
        total = db.query(JobRun).filter(JobRun.status == status).count()
    
    # 分页
    stmt = stmt.offset(offset).limit(limit)
    runs = db.execute(stmt).scalars().all()
    
    # 转换为字典
    items = []
    for run in runs:
        item = {
            "run_id": run.run_id,
            "job_id": run.job_id,
            "status": run.status,
            "started_at": run.started_at.isoformat(),
            "finished_at": run.finished_at.isoformat() if run.finished_at else None,
            "duration_ms": run.duration_ms,
            "error_message": run.error_message,
        }
        items.append(item)
    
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


@router.get("/{run_id}", response_model=SuccessResponse[dict])
def get_job_run_detail(
    run_id: str,
    db: Annotated[Session, Depends(get_db)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
) -> dict[str, Any]:
    """
    获取单次任务运行的详情。
    """
    stmt = select(JobRun).where(JobRun.run_id == run_id)
    run = db.execute(stmt).scalar_one_or_none()
    if not run:
        from aicrypto.common.errors import AICryptoError, ErrorCode
        raise AICryptoError(ErrorCode.NOT_FOUND, message=f"JobRun {run_id} not found")
    
    data = {
        "run_id": run.run_id,
        "job_id": run.job_id,
        "status": run.status,
        "started_at": run.started_at.isoformat(),
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "duration_ms": run.duration_ms,
        "error_message": run.error_message,
        "metadata": run.metadata,
    }
    
    return success_payload(
        data,
        request_id=ctx.request_id,
        trace_id=ctx.trace_id,
        generated_at=now(),
    )
