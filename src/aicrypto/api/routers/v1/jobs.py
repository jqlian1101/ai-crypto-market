"""任务运行记录 API（P5）。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from aicrypto.api.auth import require_auth
from aicrypto.api.dependencies import RequestContext, get_request_context
from aicrypto.common.clock import now
from aicrypto.common.errors import AICryptoError, ErrorCode
from aicrypto.common.responses import SuccessResponse, success_payload
from aicrypto.infrastructure.database.models.scheduler import JobRun
from aicrypto.infrastructure.database.session import get_db

router = APIRouter(prefix="/jobs/runs", dependencies=[Depends(require_auth)])


def _duration_ms(run: JobRun) -> int | None:
    """由 started_at / finished_at 推导耗时（模型不存 duration_ms）。"""
    if run.finished_at is None:
        return None
    delta = run.finished_at - run.started_at
    return int(delta.total_seconds() * 1000)


def _error_message(run: JobRun) -> str | None:
    """从 error JSON 中取出可读错误信息。"""
    if not run.error:
        return None
    if isinstance(run.error, dict):
        message = run.error.get("message")
        return str(message) if message is not None else str(run.error)
    return str(run.error)


def _serialize(run: JobRun) -> dict[str, Any]:
    return {
        "run_id": run.job_run_id,
        "job_id": run.job_id,
        "status": run.status,
        "attempt": run.attempt,
        "is_backfill": run.is_backfill,
        "scheduled_at": run.scheduled_at.isoformat(),
        "started_at": run.started_at.isoformat(),
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "duration_ms": _duration_ms(run),
        "error_message": _error_message(run),
    }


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
    filters = []
    if job_id:
        filters.append(JobRun.job_id == job_id)
    if status:
        filters.append(JobRun.status == status)

    total = db.execute(select(func.count()).select_from(JobRun).where(*filters)).scalar_one()
    stmt = (
        select(JobRun).where(*filters).order_by(desc(JobRun.started_at)).offset(offset).limit(limit)
    )
    runs = db.execute(stmt).scalars().all()

    return success_payload(
        {
            "items": [_serialize(run) for run in runs],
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
    stmt = select(JobRun).where(JobRun.job_run_id == run_id)
    run = db.execute(stmt).scalar_one_or_none()
    if run is None:
        raise AICryptoError(ErrorCode.COMMON_NOT_FOUND, message=f"JobRun {run_id} not found")

    data = _serialize(run)
    data["result"] = run.result
    data["idempotency_key"] = run.idempotency_key
    data["output_ref"] = run.output_ref

    return success_payload(
        data,
        request_id=ctx.request_id,
        trace_id=ctx.trace_id,
        generated_at=now(),
    )
