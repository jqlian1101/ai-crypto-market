"""实验只读视图的响应模型（离线配对实验）。

字段集合与 :mod:`aicrypto.services.experiments` 的聚合结果一致；
``extra`` 永远不整体透出，只暴露白名单字段。
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AgreementStatus = Literal["OK", "INSUFFICIENT_SAMPLE"]
ExperimentStatus = Literal["AVAILABLE", "CORRUPT"]
AgreementVerdict = Literal["AGREE", "DISAGREE", "NOT_COMPARABLE"]
Direction = Literal["BULLISH", "BEARISH", "NEUTRAL", "UNKNOWN"]


class AgreementSummaryOut(BaseModel):
    """方向一致率（不是准确率）。"""

    model_config = ConfigDict(extra="forbid")

    comparable_pairs: int = Field(description="两侧方向都明确的有效配对样本数")
    agreements: int = Field(description="方向一致的样本数")
    agreement_rate: str | None = Field(
        default=None, description="方向一致率（0–1 decimal 字符串）；样本不足时为 null"
    )
    min_sample_size: int = Field(description="可排名所需的最小样本量")
    status: AgreementStatus
    can_rank: bool


class ExperimentSummaryOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    kind: str
    status: ExperimentStatus
    generated_at: str
    pair_count: int | None
    origin: str
    agreement: AgreementSummaryOut | None
    error_code: str | None


class ExperimentListOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ExperimentSummaryOut]
    total: int
    corrupt_count: int


class PathStatsOut(BaseModel):
    """单条路径的统计。成本为 decimal 字符串。"""

    model_config = ConfigDict(extra="forbid")

    ok_count: int
    failed_count: int
    latency_p50_ms: int | None
    latency_mean_ms: int | None
    latency_sample_size: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cost_usd: str


class PairPathOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool
    direction: Direction
    latency_ms: int | None
    input_tokens: int
    output_tokens: int
    cost_usd: str
    error: str | None = Field(default=None, description="已脱敏并截断")
    evidence_count: int | None
    effective_tier: str | None
    degraded_reason: str | None
    missing_agents: list[str]
    conflicts: int | None


class PairOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    snapshot_id: str
    as_of: str
    agreement: AgreementVerdict
    single: PairPathOut
    multi: PairPathOut


class ExperimentDetailOut(ExperimentSummaryOut):
    model_config = ConfigDict(extra="forbid")

    source_script: str
    read_only: bool
    note: str
    paths: dict[Literal["single", "multi"], PathStatsOut]
    missing_agents: list[str]
    pairs: list[PairOut]


__all__ = [
    "AgreementSummaryOut",
    "ExperimentDetailOut",
    "ExperimentListOut",
    "ExperimentSummaryOut",
    "PairOut",
    "PairPathOut",
    "PathStatsOut",
]
