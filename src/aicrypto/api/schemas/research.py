"""历史相似行情检索 HTTP 契约（PRD 6.1 / 24.1）。

相似行情检索只做**研究参考**：结果是历史连续窗口的确定性相似度排序，
不代表未来必然重复（PRD 6.1）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from aicrypto.api.schemas.market import MarketType

ResearchTimeframe = Literal["5m", "15m", "1h", "4h"]
ResearchStatus = Literal["OK", "NO_MATCHES", "INSUFFICIENT_DATA"]


class ResearchQueryEcho(BaseModel):
    """实际生效的查询条件（含服务端默认值）。"""

    symbol: str
    market_type: MarketType
    timeframe: ResearchTimeframe
    lookback_days: int
    limit: int
    window_bars: int


class ResearchSimilarityComponents(BaseModel):
    """相似度的分项贡献，便于解释为什么匹配。"""

    shape: float = Field(ge=0, le=1, description="z 标准化对数价格路径的余弦相似度")
    volatility: float = Field(ge=0, le=1, description="已实现波动的比值相似度")
    volume: float = Field(ge=0, le=1, description="窗口平均成交量的比值相似度")


class ResearchMatchPayload(BaseModel):
    """一个历史相似窗口。"""

    id: str = Field(description="确定性窗口 ID，同一窗口在每次查询中保持一致")
    symbol: str
    similarity: float = Field(ge=0, le=1)
    occurred_at: datetime = Field(description="候选窗口最后一根 K 线的收盘时间（UTC）")
    regime: str = Field(description="窗口内的 K 线市场状态")
    summary: str = Field(description="可读的情景摘要，含相似度分项")
    components: ResearchSimilarityComponents


class ResearchAlgorithmInfo(BaseModel):
    """算法口径，随响应返回，便于复核。"""

    formula_version: str
    window_bars: int
    min_similarity: float
    weights: dict[str, float]
    features: list[str]
    overlap_suppression: bool
    max_scan_bars: int


class ResearchSimilarPayload(BaseModel):
    """``GET /api/v1/research/similar`` 的 ``data``。"""

    matches: list[ResearchMatchPayload]
    query: ResearchQueryEcho
    status: ResearchStatus
    reason: str | None = Field(default=None, description="无结果或数据不足时的原因")
    query_regime: str | None = Field(default=None, description="查询窗口自身的市场状态")
    candles_considered: int = Field(ge=0)
    windows_evaluated: int = Field(ge=0)
    windows_rejected_gap: int = Field(ge=0)
    algorithm: ResearchAlgorithmInfo
    disclaimer: str


__all__ = [
    "ResearchAlgorithmInfo",
    "ResearchMatchPayload",
    "ResearchQueryEcho",
    "ResearchSimilarPayload",
    "ResearchSimilarityComponents",
    "ResearchStatus",
    "ResearchTimeframe",
]
