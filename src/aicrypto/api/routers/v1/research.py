"""历史研究 API（``/api/v1/research``，PRD 6.1）。

- ``GET /api/v1/research/similar``：可解释的确定性相似行情检索；
- 只读已收盘 K 线，不调用 LLM，不写库。
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from aicrypto.api.auth import require_auth
from aicrypto.api.dependencies import RequestContext, get_request_context
from aicrypto.api.schemas.research import ResearchSimilarPayload
from aicrypto.common.clock import now
from aicrypto.common.responses import SuccessResponse, success_payload
from aicrypto.domain.research.similarity import (
    DEFAULT_WINDOW_BARS,
    MAX_WINDOW_BARS,
    MIN_WINDOW_BARS,
)
from aicrypto.infrastructure.database.session import get_db
from aicrypto.services import research

router = APIRouter(prefix="/research", dependencies=[Depends(require_auth)])


@router.get(
    "/similar",
    summary="历史相似行情检索",
    response_model=SuccessResponse[ResearchSimilarPayload],
)
def similar_markets(
    db: Annotated[Session, Depends(get_db)],
    ctx: Annotated[RequestContext, Depends(get_request_context)],
    symbol: Annotated[str, Query(min_length=1, max_length=32, description="交易对，如 BTCUSDT")],
    lookback_days: Annotated[int, Query(ge=1, le=365, description="回看天数")] = 30,
    limit: Annotated[int, Query(ge=1, le=100, description="结果数量上限")] = 20,
    market_type: Annotated[str, Query(description="SPOT / USDM_FUTURES")] = research.DEFAULT_MARKET_TYPE,
    timeframe: Annotated[
        Literal["5m", "15m", "1h", "4h"], Query(description="K 线周期")
    ] = "1h",
    window_bars: Annotated[
        int,
        Query(ge=MIN_WINDOW_BARS, le=MAX_WINDOW_BARS, description="相似窗口根数"),
    ] = DEFAULT_WINDOW_BARS,
) -> dict[str, Any]:
    """检索与最新窗口相似的历史已收盘 K 线窗口。

    结果仅用于研究参考，不代表未来必然重复；数据不足时返回
    ``INSUFFICIENT_DATA`` 而不是伪造结果。
    """
    cutoff = now()
    data = research.similar_research(
        db,
        symbol=symbol,
        market_type=market_type,
        timeframe=timeframe,
        lookback_days=lookback_days,
        limit=limit,
        window_bars=window_bars,
        as_of=cutoff,
    )
    return success_payload(
        data, request_id=ctx.request_id, trace_id=ctx.trace_id, generated_at=cutoff
    )


__all__ = ["router"]
