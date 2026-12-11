"""离线配对实验产物读取与聚合（只读）。

数据来源：``scripts/compare_agents.py`` 在 ``docs/experiments/`` 下生成的
``agent_compare_<YYYYMMDDTHHMMSSZ>.json``。每个文件是一批**冻结快照**上
「单 Agent」与「多 Agent」两条路径的配对结果。

本模块只做三件事：

1. **安全定位文件**：实验 id 严格匹配时间戳格式，解析后的路径必须仍位于
   产物根目录内（防路径遍历、防符号链接逃逸）；根目录由
   :data:`aicrypto.config.settings.PROJECT_ROOT` 派生，不依赖进程 cwd。
2. **受限读取**：限制单文件大小与记录数，损坏文件抛受控错误，而不是伪装成空列表。
3. **白名单聚合**：只暴露已知字段；``error`` 先脱敏再截断；``extra`` 只取白名单键。
   方向一致性只统计两侧都是明确方向的样本，``unavailable``/``unknown`` 不计入。

注意：这是**离线配对实验的只读视图**，不是完整的异步实验管理，也不触发任何
LLM 调用或交易。
"""

from __future__ import annotations

import datetime as dt
import json
import re
import statistics
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from aicrypto.common.errors import AICryptoError, ErrorCode
from aicrypto.common.redaction import redact
from aicrypto.config.settings import PROJECT_ROOT

#: 默认产物根目录（由源码位置推导，与 cwd 无关）。
ARTIFACT_DIR = PROJECT_ROOT / "docs" / "experiments"

_FILE_PREFIX = "agent_compare_"
_FILE_SUFFIX = ".json"
_ID_PATTERN = re.compile(r"^\d{8}T\d{6}Z$")
_FILE_PATTERN = re.compile(r"^agent_compare_(\d{8}T\d{6}Z)\.json$")

#: 单文件大小上限（2 MiB）与单文件配对记录数上限。
DEFAULT_MAX_FILE_BYTES = 2 * 1024 * 1024
DEFAULT_MAX_RECORDS = 500

#: 方向一致率的最小样本量（与评估口径一致：不足则只显示计数、不排名）。
MIN_AGREEMENT_SAMPLE = 30

#: 允许从 ``extra`` 透出的字段（白名单，其余一律丢弃）。
ALLOWED_EXTRA_KEYS = frozenset({"effective_tier", "degraded_reason", "missing_agents", "conflicts"})

KIND = "PAIRED_AGENT_COMPARISON"
ORIGIN = "OFFLINE_PAIRED_EXPERIMENT"
SOURCE_SCRIPT = "scripts/compare_agents.py"

_DIRECTION_BULLISH = "BULLISH"
_DIRECTION_BEARISH = "BEARISH"
_DIRECTION_NEUTRAL = "NEUTRAL"
_DIRECTION_UNKNOWN = "UNKNOWN"

_AGREE = "AGREE"
_DISAGREE = "DISAGREE"
_NOT_COMPARABLE = "NOT_COMPARABLE"

_EXPERIMENT_NOTE = (
    "来源：scripts/compare_agents.py 生成的离线配对实验产物"
    "（同一批冻结快照上的单 Agent vs 多 Agent）。只读展示，"
    "不是完整的异步实验管理，不提供触发分析或交易的能力。"
)


class ExperimentArtifactError(AICryptoError):
    """产物损坏/超限等受控错误。

    ``details`` 只包含实验 id 与稳定的原因码，**不包含**原始文件内容或异常文本。
    """

    def __init__(self, experiment_id: str, reason: str) -> None:
        super().__init__(
            ErrorCode.DATA_QUALITY_INVALID,
            message="实验产物不可用",
            details={"experiment_id": experiment_id, "reason": reason},
        )


def _not_found(experiment_id: str) -> AICryptoError:
    return AICryptoError(
        ErrorCode.COMMON_NOT_FOUND,
        message="实验不存在",
        details={"experiment_id": experiment_id[:64]},
    )


# ============================================================================
# 原始产物（受限解析）
# ============================================================================


class _RawPath(BaseModel):
    """产物中单条路径的结果。未知字段一律丢弃。"""

    model_config = ConfigDict(extra="ignore")

    ok: bool = False
    latency_ms: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: Decimal | None = None
    bias: str | None = None
    evidence_count: int | None = None
    error: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class _RawPair(BaseModel):
    """产物中的一个快照配对。"""

    model_config = ConfigDict(extra="ignore")

    snapshot_id: str
    as_of: str | None = None
    single: _RawPath
    multi: _RawPath
    verdict_match: bool | None = None


def normalize_direction(bias: str | None) -> str:
    """把方向标签归一化为 ``BULLISH`` / ``BEARISH`` / ``NEUTRAL`` / ``UNKNOWN``。

    只有**明确**的标签才算有效方向：

    - ``unavailable`` / ``unknown`` / 空值 → ``UNKNOWN``；
    - ``bearish_neutral`` / ``bullish_neutral`` 这类带保留的标签 → ``UNKNOWN``，
      避免把「倾向」当成精确中性从而虚高一致率。
    """
    if bias is None:
        return _DIRECTION_UNKNOWN
    text = str(bias).strip().lower()
    if not text or "unavailable" in text or text in {"unknown", "n/a", "na", "none", "null"}:
        return _DIRECTION_UNKNOWN
    if text in {"bullish", "bull"}:
        return _DIRECTION_BULLISH
    if text in {"bearish", "bear"}:
        return _DIRECTION_BEARISH
    if text in {"neutral", "flat", "range"}:
        return _DIRECTION_NEUTRAL
    return _DIRECTION_UNKNOWN


def _pair_agreement(single: _RawPath, multi: _RawPath) -> str:
    single_direction = normalize_direction(single.bias)
    multi_direction = normalize_direction(multi.bias)
    if not single.ok or not multi.ok:
        return _NOT_COMPARABLE
    if _DIRECTION_UNKNOWN in (single_direction, multi_direction):
        return _NOT_COMPARABLE
    return _AGREE if single_direction == multi_direction else _DISAGREE


def _sanitize_text(value: str | None, *, limit: int = 300) -> str | None:
    """脱敏并截断自由文本（错误信息、降级原因）。"""
    if not value:
        return None
    return redact(str(value))[:limit]


def _finite_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _extra_fields(extra: dict[str, Any]) -> dict[str, Any]:
    """只取白名单字段，绝不整体透出 ``extra``。"""
    fields: dict[str, Any] = {}
    extra = {key: value for key, value in extra.items() if key in ALLOWED_EXTRA_KEYS}
    tier = extra.get("effective_tier")
    if isinstance(tier, str) and tier:
        fields["effective_tier"] = tier[:64]

    degraded = extra.get("degraded_reason")
    if isinstance(degraded, str) and degraded:
        fields["degraded_reason"] = _sanitize_text(degraded, limit=200)

    missing = extra.get("missing_agents")
    if isinstance(missing, list):
        fields["missing_agents"] = sorted(
            {str(item)[:64] for item in missing if isinstance(item, str) and item}
        )

    conflicts = _finite_int(extra.get("conflicts"))
    if conflicts is not None:
        fields["conflicts"] = conflicts
    return fields


# ============================================================================
# 聚合结果（JSON 安全）
# ============================================================================


@dataclass(frozen=True, slots=True)
class AgreementSummary:
    comparable_pairs: int
    agreements: int
    agreement_rate: str | None
    min_sample_size: int
    status: str
    can_rank: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "comparable_pairs": self.comparable_pairs,
            "agreements": self.agreements,
            "agreement_rate": self.agreement_rate,
            "min_sample_size": self.min_sample_size,
            "status": self.status,
            "can_rank": self.can_rank,
        }


@dataclass(frozen=True, slots=True)
class PathStats:
    ok_count: int
    failed_count: int
    latency_p50_ms: int | None
    latency_mean_ms: int | None
    latency_sample_size: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cost_usd: Decimal

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok_count": self.ok_count,
            "failed_count": self.failed_count,
            "latency_p50_ms": self.latency_p50_ms,
            "latency_mean_ms": self.latency_mean_ms,
            "latency_sample_size": self.latency_sample_size,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "cost_usd": format(self.cost_usd, "f"),
        }


@dataclass(frozen=True, slots=True)
class PairPathDetail:
    ok: bool
    direction: str
    latency_ms: int | None
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    error: str | None
    evidence_count: int | None
    effective_tier: str | None
    degraded_reason: str | None
    missing_agents: list[str]
    conflicts: int | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "direction": self.direction,
            "latency_ms": self.latency_ms,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost_usd": format(self.cost_usd, "f"),
            "error": self.error,
            "evidence_count": self.evidence_count,
            "effective_tier": self.effective_tier,
            "degraded_reason": self.degraded_reason,
            "missing_agents": self.missing_agents,
            "conflicts": self.conflicts,
        }


@dataclass(frozen=True, slots=True)
class PairDetail:
    snapshot_id: str
    as_of: str
    agreement: str
    single: PairPathDetail
    multi: PairPathDetail

    def to_dict(self) -> dict[str, Any]:
        return {
            "snapshot_id": self.snapshot_id,
            "as_of": self.as_of,
            "agreement": self.agreement,
            "single": self.single.to_dict(),
            "multi": self.multi.to_dict(),
        }


@dataclass(frozen=True, slots=True)
class ExperimentSummary:
    id: str
    kind: str
    status: str
    generated_at: str
    pair_count: int | None
    origin: str
    agreement: AgreementSummary | None
    error_code: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "status": self.status,
            "generated_at": self.generated_at,
            "pair_count": self.pair_count,
            "origin": self.origin,
            "agreement": self.agreement.to_dict() if self.agreement else None,
            "error_code": self.error_code,
        }


@dataclass(frozen=True, slots=True)
class ExperimentList:
    items: list[ExperimentSummary]

    @property
    def corrupt_count(self) -> int:
        return sum(1 for item in self.items if item.status == "CORRUPT")

    def to_dict(self) -> dict[str, Any]:
        return {
            "items": [item.to_dict() for item in self.items],
            "total": len(self.items),
            "corrupt_count": self.corrupt_count,
        }


@dataclass(frozen=True, slots=True)
class ExperimentDetail:
    summary: ExperimentSummary
    single: PathStats
    multi: PathStats
    pairs: list[PairDetail]
    missing_agents: list[str]

    def to_dict(self) -> dict[str, Any]:
        summary = self.summary
        return {
            **summary.to_dict(),
            "source_script": SOURCE_SCRIPT,
            "read_only": True,
            "note": _EXPERIMENT_NOTE,
            "paths": {"single": self.single.to_dict(), "multi": self.multi.to_dict()},
            "missing_agents": self.missing_agents,
            "pairs": [pair.to_dict() for pair in self.pairs],
        }


# ============================================================================
# 读取器
# ============================================================================


def _generated_at(experiment_id: str) -> str:
    moment = dt.datetime.strptime(experiment_id, "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.UTC)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _aggregate_agreement(pairs: list[_RawPair]) -> AgreementSummary:
    comparable = 0
    agreements = 0
    for pair in pairs:
        verdict = _pair_agreement(pair.single, pair.multi)
        if verdict == _NOT_COMPARABLE:
            continue
        comparable += 1
        if verdict == _AGREE:
            agreements += 1
    can_rank = comparable >= MIN_AGREEMENT_SAMPLE
    rate = (
        str((Decimal(agreements) / Decimal(comparable)).quantize(Decimal("0.0001")))
        if can_rank and comparable
        else None
    )
    return AgreementSummary(
        comparable_pairs=comparable,
        agreements=agreements,
        agreement_rate=rate,
        min_sample_size=MIN_AGREEMENT_SAMPLE,
        status="OK" if can_rank else "INSUFFICIENT_SAMPLE",
        can_rank=can_rank,
    )


def _path_stats(pairs: list[_RawPair], attribute: str) -> PathStats:
    paths = [getattr(pair, attribute) for pair in pairs]
    successful = [path for path in paths if path.ok]
    latencies = [path.latency_ms for path in successful if path.latency_ms is not None]
    input_tokens = sum(path.input_tokens or 0 for path in paths)
    output_tokens = sum(path.output_tokens or 0 for path in paths)
    cost = sum((path.cost_usd or Decimal(0) for path in paths), Decimal(0))
    return PathStats(
        ok_count=len(successful),
        failed_count=len(paths) - len(successful),
        latency_p50_ms=round(float(statistics.median(latencies))) if latencies else None,
        latency_mean_ms=round(float(statistics.fmean(latencies))) if latencies else None,
        latency_sample_size=len(latencies),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=input_tokens + output_tokens,
        cost_usd=cost,
    )


def _pair_path_detail(path: _RawPath) -> PairPathDetail:
    extras = _extra_fields(path.extra)
    return PairPathDetail(
        ok=path.ok,
        direction=normalize_direction(path.bias),
        latency_ms=path.latency_ms,
        input_tokens=path.input_tokens or 0,
        output_tokens=path.output_tokens or 0,
        cost_usd=path.cost_usd or Decimal(0),
        error=_sanitize_text(path.error),
        evidence_count=path.evidence_count,
        effective_tier=extras.get("effective_tier"),
        degraded_reason=extras.get("degraded_reason"),
        missing_agents=list(extras.get("missing_agents", [])),
        conflicts=extras.get("conflicts"),
    )


class ExperimentArtifactReader:
    """只读实验产物读取器。

    参数可注入，便于测试；生产默认使用 :data:`ARTIFACT_DIR`。
    """

    def __init__(
        self,
        root: Path | None = None,
        *,
        max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
        max_records: int = DEFAULT_MAX_RECORDS,
    ) -> None:
        self._root = Path(root) if root is not None else ARTIFACT_DIR
        self._max_file_bytes = max_file_bytes
        self._max_records = max_records

    @property
    def root(self) -> Path:
        return self._root

    def _experiment_ids(self) -> list[str]:
        if not self._root.is_dir():
            return []
        ids: list[str] = []
        for entry in self._root.iterdir():
            match = _FILE_PATTERN.fullmatch(entry.name)
            if match and entry.is_file():
                ids.append(match.group(1))
        return sorted(ids, reverse=True)

    def _resolve(self, experiment_id: str) -> Path:
        if not _ID_PATTERN.fullmatch(experiment_id):
            raise _not_found(experiment_id)
        filename = f"{_FILE_PREFIX}{experiment_id}{_FILE_SUFFIX}"
        try:
            root = self._root.resolve()
            candidate = (self._root / filename).resolve()
        except OSError:
            raise _not_found(experiment_id) from None
        # 解析后必须仍直接位于根目录内：同时挡住 ../ 与符号链接逃逸。
        if candidate.parent != root or not candidate.is_file():
            raise _not_found(experiment_id)
        return candidate

    def _load_pairs(self, experiment_id: str, path: Path) -> list[_RawPair]:
        try:
            size = path.stat().st_size
        except OSError:
            raise ExperimentArtifactError(experiment_id, "artifact_unreadable") from None
        if size > self._max_file_bytes:
            raise ExperimentArtifactError(experiment_id, "artifact_too_large")

        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            raise ExperimentArtifactError(experiment_id, "artifact_unreadable") from None

        try:
            payload = json.loads(text, parse_float=Decimal)
        except json.JSONDecodeError:
            raise ExperimentArtifactError(experiment_id, "artifact_invalid_json") from None
        if not isinstance(payload, list):
            raise ExperimentArtifactError(experiment_id, "artifact_not_a_list")
        if len(payload) > self._max_records:
            raise ExperimentArtifactError(experiment_id, "artifact_too_many_records")

        pairs: list[_RawPair] = []
        for item in payload:
            if not isinstance(item, dict):
                raise ExperimentArtifactError(experiment_id, "artifact_schema_invalid")
            try:
                pairs.append(_RawPair.model_validate(item))
            except ValidationError:
                raise ExperimentArtifactError(experiment_id, "artifact_schema_invalid") from None
        return pairs

    def _summary(self, experiment_id: str, pairs: list[_RawPair]) -> ExperimentSummary:
        return ExperimentSummary(
            id=experiment_id,
            kind=KIND,
            status="AVAILABLE",
            generated_at=_generated_at(experiment_id),
            pair_count=len(pairs),
            origin=ORIGIN,
            agreement=_aggregate_agreement(pairs),
            error_code=None,
        )

    def list_experiments(self) -> ExperimentList:
        """列出全部产物；损坏文件标记为 ``CORRUPT``，不伪装成空列表。"""
        items: list[ExperimentSummary] = []
        for experiment_id in self._experiment_ids():
            try:
                pairs = self._load_pairs(experiment_id, self._resolve(experiment_id))
            except ExperimentArtifactError as exc:
                items.append(
                    ExperimentSummary(
                        id=experiment_id,
                        kind=KIND,
                        status="CORRUPT",
                        generated_at=_generated_at(experiment_id),
                        pair_count=None,
                        origin=ORIGIN,
                        agreement=None,
                        error_code=str(exc.details.get("reason", "artifact_corrupt")),
                    )
                )
                continue
            items.append(self._summary(experiment_id, pairs))
        return ExperimentList(items=items)

    def get_experiment(self, experiment_id: str) -> ExperimentDetail:
        """读取单个实验；缺文件 404，损坏文件抛受控 409。"""
        path = self._resolve(experiment_id)
        pairs = self._load_pairs(experiment_id, path)
        summary = self._summary(experiment_id, pairs)

        details = [
            PairDetail(
                snapshot_id=pair.snapshot_id[:128],
                as_of=(pair.as_of or "")[:64],
                agreement=_pair_agreement(pair.single, pair.multi),
                single=_pair_path_detail(pair.single),
                multi=_pair_path_detail(pair.multi),
            )
            for pair in pairs
        ]
        missing = Counter(agent for detail in details for agent in detail.multi.missing_agents)
        return ExperimentDetail(
            summary=summary,
            single=_path_stats(pairs, "single"),
            multi=_path_stats(pairs, "multi"),
            pairs=details,
            missing_agents=sorted(missing),
        )


__all__ = [
    "ARTIFACT_DIR",
    "KIND",
    "MIN_AGREEMENT_SAMPLE",
    "ORIGIN",
    "SOURCE_SCRIPT",
    "AgreementSummary",
    "ExperimentArtifactError",
    "ExperimentArtifactReader",
    "ExperimentDetail",
    "ExperimentList",
    "ExperimentSummary",
    "normalize_direction",
]
