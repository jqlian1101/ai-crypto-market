"""实验只读 API（离线配对实验产物）。

来源是 ``scripts/compare_agents.py`` 生成的 ``docs/experiments/*.json``，
**不是**完整的异步实验管理：没有创建/触发端点，也不调用 LLM 或交易。

路由挂载：``router`` 位于 ``/api/v1/research/experiments``；
``compat_router`` 提供 ``/api/v1/experiments`` 兼容别名（前端占位页曾指向该路径）。
两者共用同一组处理器。
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends

from aicrypto.api.auth import require_auth
from aicrypto.api.dependencies import RequestContext, get_request_context
from aicrypto.api.schemas.experiments import ExperimentDetailOut, ExperimentListOut
from aicrypto.common.clock import now
from aicrypto.common.responses import SuccessResponse, success_payload
from aicrypto.services.experiments import ExperimentArtifactReader

router = APIRouter(
    prefix="/research/experiments",
    tags=["experiments"],
    dependencies=[Depends(require_auth)],
)
compat_router = APIRouter(
    prefix="/experiments",
    tags=["experiments"],
    dependencies=[Depends(require_auth)],
)


def get_experiment_reader() -> ExperimentArtifactReader:
    """依赖：产物读取器。根目录由源码位置推导，不依赖 cwd。"""
    return ExperimentArtifactReader()


@router.get("", response_model=SuccessResponse[ExperimentListOut])
@compat_router.get("", response_model=SuccessResponse[ExperimentListOut], include_in_schema=False)
def list_experiments(
    reader: Annotated[ExperimentArtifactReader, Depends(get_experiment_reader)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
) -> dict[str, Any]:
    """列出实验产物；损坏文件标记为 ``CORRUPT`` 并给出原因码。"""
    data = reader.list_experiments().to_dict()
    return success_payload(
        data, request_id=ctx.request_id, trace_id=ctx.trace_id, generated_at=now()
    )


@router.get("/{experiment_id}", response_model=SuccessResponse[ExperimentDetailOut])
@compat_router.get(
    "/{experiment_id}", response_model=SuccessResponse[ExperimentDetailOut], include_in_schema=False
)
def get_experiment(
    experiment_id: str,
    reader: Annotated[ExperimentArtifactReader, Depends(get_experiment_reader)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
) -> dict[str, Any]:
    """实验详情：样本数、成功/失败、p50/平均延迟、总 token/cost 与逐快照配对明细。

    - 文件不存在或 id 非法 → 404 ``COMMON_NOT_FOUND``；
    - 文件损坏/超限 → 409 ``DATA_QUALITY_INVALID``（受控错误，不返回假空列表）。
    """
    data = reader.get_experiment(experiment_id).to_dict()
    return success_payload(
        data, request_id=ctx.request_id, trace_id=ctx.trace_id, generated_at=now()
    )


__all__ = ["compat_router", "get_experiment_reader", "router"]
