"""离线配对实验产物读取器的单元测试。

覆盖：方向归一化、有效一致样本口径、延迟/token/成本聚合、错误脱敏、
extra 白名单、路径遍历防护、损坏文件受控错误、大小与记录数限制。
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from aicrypto.common.errors import AICryptoError, ErrorCode
from aicrypto.services.experiments import (
    MIN_AGREEMENT_SAMPLE,
    ExperimentArtifactError,
    ExperimentArtifactReader,
    normalize_direction,
)

_EXPERIMENT_ID = "20261128T144057Z"


def _path(
    *,
    ok: bool = True,
    bias: str | None = "bearish",
    latency_ms: int | None = 1000,
    input_tokens: int = 10,
    output_tokens: int = 2,
    cost_usd: float = 0.01,
    error: str | None = None,
    extra: dict | None = None,
) -> dict:
    return {
        "ok": ok,
        "latency_ms": latency_ms,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cost_usd": cost_usd,
        "bias": bias,
        "evidence_count": 3,
        "error": error,
        "extra": extra or {},
    }


def _pair(
    snapshot_id: str = "snap_1",
    *,
    single: dict | None = None,
    multi: dict | None = None,
) -> dict:
    return {
        "snapshot_id": snapshot_id,
        "as_of": "2026-11-28T09:20:36+00:00",
        "single": single or _path(),
        "multi": multi or _path(),
        "verdict_match": False,
    }


def _write(root: Path, pairs: list[dict], experiment_id: str = _EXPERIMENT_ID) -> Path:
    path = root / f"agent_compare_{experiment_id}.json"
    path.write_text(json.dumps(pairs, ensure_ascii=False), encoding="utf-8")
    return path


@pytest.fixture
def artifact_root(tmp_path: Path) -> Path:
    return tmp_path / "experiments"


class TestNormalizeDirection:
    @pytest.mark.parametrize(
        ("bias", "expected"),
        [
            ("bearish", "BEARISH"),
            ("BULLISH", "BULLISH"),
            ("neutral", "NEUTRAL"),
            ("unavailable", "UNKNOWN"),
            ("unknown", "UNKNOWN"),
            (None, "UNKNOWN"),
            ("", "UNKNOWN"),
            # 带保留的标签不得当作精确中性
            ("bearish_neutral", "UNKNOWN"),
            ("bullish_neutral", "UNKNOWN"),
        ],
    )
    def test_normalizes(self, bias: str | None, expected: str) -> None:
        assert normalize_direction(bias) == expected


class TestGetExperiment:
    def test_aggregates_counts_latency_tokens_and_cost(self, artifact_root: Path) -> None:
        artifact_root.mkdir(parents=True)
        _write(
            artifact_root,
            [
                _pair(
                    "snap_a",
                    single=_path(latency_ms=1000, input_tokens=10, output_tokens=1, cost_usd=0.1),
                    multi=_path(latency_ms=3000, input_tokens=100, output_tokens=5, cost_usd=0.4),
                ),
                _pair(
                    "snap_b",
                    single=_path(latency_ms=2000, input_tokens=20, output_tokens=1, cost_usd=0.2),
                    multi=_path(latency_ms=5000, input_tokens=200, output_tokens=5, cost_usd=0.6),
                ),
            ],
        )

        detail = ExperimentArtifactReader(root=artifact_root).get_experiment(_EXPERIMENT_ID)

        assert detail.single.ok_count == 2
        assert detail.single.failed_count == 0
        assert detail.single.latency_p50_ms == 1500
        assert detail.single.latency_mean_ms == 1500
        assert detail.single.total_tokens == 32
        assert detail.single.cost_usd == Decimal("0.3")
        assert detail.multi.latency_p50_ms == 4000
        assert detail.multi.total_tokens == 310
        assert detail.multi.cost_usd == Decimal("1.0")
        payload = detail.to_dict()
        assert payload["paths"]["single"]["cost_usd"] == "0.3"
        assert payload["read_only"] is True

    def test_failed_path_counted_but_latency_only_for_success(self, artifact_root: Path) -> None:
        artifact_root.mkdir(parents=True)
        _write(
            artifact_root,
            [
                _pair(
                    single=_path(ok=False, bias=None, latency_ms=9000, cost_usd=0.0),
                    multi=_path(latency_ms=1000),
                )
            ],
        )

        detail = ExperimentArtifactReader(root=artifact_root).get_experiment(_EXPERIMENT_ID)

        assert detail.single.failed_count == 1
        assert detail.single.ok_count == 0
        assert detail.single.latency_p50_ms is None
        assert detail.multi.ok_count == 1

    def test_unavailable_direction_is_not_a_comparable_sample(self, artifact_root: Path) -> None:
        artifact_root.mkdir(parents=True)
        _write(
            artifact_root,
            [
                # 多 Agent 方向 unavailable → 不计入有效一致样本
                _pair(single=_path(bias="bearish"), multi=_path(bias="unavailable")),
                # 两侧明确且一致
                _pair(single=_path(bias="bearish"), multi=_path(bias="bearish")),
                # 两侧明确但不一致
                _pair(single=_path(bias="bearish"), multi=_path(bias="bullish")),
            ],
        )

        agreement = (
            ExperimentArtifactReader(root=artifact_root)
            .get_experiment(_EXPERIMENT_ID)
            .summary.agreement
        )

        assert agreement is not None
        assert agreement.comparable_pairs == 2
        assert agreement.agreements == 1
        assert agreement.status == "INSUFFICIENT_SAMPLE"
        assert agreement.can_rank is False
        # 样本不足不得给出比率
        assert agreement.agreement_rate is None

    def test_has_enough_samples_marks_ok(self, artifact_root: Path) -> None:
        artifact_root.mkdir(parents=True)
        _write(
            artifact_root,
            [
                _pair(single=_path(bias="bearish"), multi=_path(bias="bearish"))
                for _ in range(MIN_AGREEMENT_SAMPLE)
            ],
        )

        agreement = (
            ExperimentArtifactReader(root=artifact_root)
            .get_experiment(_EXPERIMENT_ID)
            .summary.agreement
        )

        assert agreement is not None
        assert agreement.can_rank is True
        assert agreement.status == "OK"
        assert agreement.agreement_rate == "1.0000"

    def test_redacts_error_and_whitelists_extra(self, artifact_root: Path) -> None:
        artifact_root.mkdir(parents=True)
        _write(
            artifact_root,
            [
                _pair(
                    single=_path(
                        ok=False,
                        bias=None,
                        error="provider failed api_key=sk-supersecret token=abc123",
                    ),
                    multi=_path(
                        bias="unavailable",
                        extra={
                            "effective_tier": "TIER_STANDARD",
                            "master_summary": "RAW SUMMARY MUST NOT LEAK",
                            "degraded_reason": "webhook https://hooks.example.com/secret/token123",
                            "missing_agents": ["risk", "liquidity"],
                            "conflicts": 2,
                            "arbitrary": {"nested": "secret"},
                        },
                    ),
                )
            ],
        )

        payload = (
            ExperimentArtifactReader(root=artifact_root).get_experiment(_EXPERIMENT_ID).to_dict()
        )
        serialized = json.dumps(payload, ensure_ascii=False)
        assert "sk-supersecret" not in serialized
        assert "abc123" not in serialized
        assert "RAW SUMMARY MUST NOT LEAK" not in serialized
        assert "token123" not in serialized
        assert "arbitrary" not in serialized
        pair = payload["pairs"][0]
        assert pair["multi"]["effective_tier"] == "TIER_STANDARD"
        assert pair["multi"]["missing_agents"] == ["liquidity", "risk"]
        assert pair["multi"]["conflicts"] == 2
        assert pair["multi"]["direction"] == "UNKNOWN"

    def test_missing_file_raises_not_found(self, artifact_root: Path) -> None:
        artifact_root.mkdir(parents=True)
        reader = ExperimentArtifactReader(root=artifact_root)
        with pytest.raises(AICryptoError) as exc_info:
            reader.get_experiment(_EXPERIMENT_ID)
        assert exc_info.value.code is ErrorCode.COMMON_NOT_FOUND
        assert exc_info.value.http_status == 404

    @pytest.mark.parametrize(
        "experiment_id",
        ["../../etc/passwd", "20261128T144057Z/../x", "not-a-timestamp", "20261128T144057Z\n"],
    )
    def test_rejects_traversal_and_malformed_ids(
        self, artifact_root: Path, experiment_id: str
    ) -> None:
        artifact_root.mkdir(parents=True)
        reader = ExperimentArtifactReader(root=artifact_root)
        with pytest.raises(AICryptoError) as exc_info:
            reader.get_experiment(experiment_id)
        assert exc_info.value.code is ErrorCode.COMMON_NOT_FOUND

    def test_symlink_escape_is_rejected(self, artifact_root: Path, tmp_path: Path) -> None:
        artifact_root.mkdir(parents=True)
        outside = tmp_path / "outside.json"
        outside.write_text("[]", encoding="utf-8")
        link = artifact_root / f"agent_compare_{_EXPERIMENT_ID}.json"
        try:
            link.symlink_to(outside)
        except OSError:
            pytest.skip("当前环境不支持符号链接")
        reader = ExperimentArtifactReader(root=artifact_root)
        with pytest.raises(AICryptoError) as exc_info:
            reader.get_experiment(_EXPERIMENT_ID)
        assert exc_info.value.code is ErrorCode.COMMON_NOT_FOUND

    def test_invalid_json_raises_controlled_error(self, artifact_root: Path) -> None:
        artifact_root.mkdir(parents=True)
        (artifact_root / f"agent_compare_{_EXPERIMENT_ID}.json").write_text(
            "{not json", encoding="utf-8"
        )
        reader = ExperimentArtifactReader(root=artifact_root)
        with pytest.raises(ExperimentArtifactError) as exc_info:
            reader.get_experiment(_EXPERIMENT_ID)
        assert exc_info.value.code is ErrorCode.DATA_QUALITY_INVALID
        assert exc_info.value.details["reason"] == "artifact_invalid_json"
        # 受控错误不得携带原始文件内容
        assert "not json" not in json.dumps(exc_info.value.details)

    def test_schema_invalid_raises_controlled_error(self, artifact_root: Path) -> None:
        artifact_root.mkdir(parents=True)
        _write(artifact_root, [{"snapshot_id": "snap_1"}])  # 缺 single / multi
        with pytest.raises(ExperimentArtifactError):
            ExperimentArtifactReader(root=artifact_root).get_experiment(_EXPERIMENT_ID)

    def test_not_a_list_raises_controlled_error(self, artifact_root: Path) -> None:
        artifact_root.mkdir(parents=True)
        (artifact_root / f"agent_compare_{_EXPERIMENT_ID}.json").write_text(
            json.dumps({"pairs": []}), encoding="utf-8"
        )
        with pytest.raises(ExperimentArtifactError) as exc_info:
            ExperimentArtifactReader(root=artifact_root).get_experiment(_EXPERIMENT_ID)
        assert exc_info.value.details["reason"] == "artifact_not_a_list"

    def test_file_size_limit(self, artifact_root: Path) -> None:
        artifact_root.mkdir(parents=True)
        _write(artifact_root, [_pair()])
        reader = ExperimentArtifactReader(root=artifact_root, max_file_bytes=8)
        with pytest.raises(ExperimentArtifactError) as exc_info:
            reader.get_experiment(_EXPERIMENT_ID)
        assert exc_info.value.details["reason"] == "artifact_too_large"

    def test_record_limit(self, artifact_root: Path) -> None:
        artifact_root.mkdir(parents=True)
        _write(artifact_root, [_pair("a"), _pair("b")])
        reader = ExperimentArtifactReader(root=artifact_root, max_records=1)
        with pytest.raises(ExperimentArtifactError) as exc_info:
            reader.get_experiment(_EXPERIMENT_ID)
        assert exc_info.value.details["reason"] == "artifact_too_many_records"


class TestListExperiments:
    def test_lists_valid_and_corrupt_artifacts(self, artifact_root: Path) -> None:
        artifact_root.mkdir(parents=True)
        _write(artifact_root, [_pair()], experiment_id="20261128T144057Z")
        (artifact_root / "agent_compare_20261129T000000Z.json").write_text(
            "broken", encoding="utf-8"
        )
        (artifact_root / "unrelated.json").write_text("[]", encoding="utf-8")

        result = ExperimentArtifactReader(root=artifact_root).list_experiments()

        assert [item.id for item in result.items] == [
            "20261129T000000Z",
            "20261128T144057Z",
        ]
        assert result.items[0].status == "CORRUPT"
        assert result.items[0].error_code == "artifact_invalid_json"
        assert result.items[1].status == "AVAILABLE"
        assert result.corrupt_count == 1

    def test_missing_root_returns_empty(self, tmp_path: Path) -> None:
        result = ExperimentArtifactReader(root=tmp_path / "nope").list_experiments()
        assert result.items == []
        payload = result.to_dict()
        assert payload == {"items": [], "total": 0, "corrupt_count": 0}

    def test_default_root_is_project_docs_dir(self) -> None:
        from aicrypto.config.settings import PROJECT_ROOT

        assert ExperimentArtifactReader().root == PROJECT_ROOT / "docs" / "experiments"
