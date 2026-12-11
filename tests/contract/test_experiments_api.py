"""实验只读 API 契约测试。

实验路由是独立模块（另一个代理正在改 ``v1/__init__.py``），因此这里在
``create_app`` 之后手动挂载 ``/api/v1`` 前缀来模拟集成，不改动共享注册文件。
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aicrypto.api.app import create_app
from aicrypto.api.routers.v1 import experiments
from aicrypto.config.settings import Settings
from aicrypto.services.experiments import ExperimentArtifactReader

_EXPERIMENT_ID = "20261128T144057Z"
_BASE = "/api/v1/research/experiments"


def _path(bias: str, *, ok: bool = True) -> dict:
    return {
        "ok": ok,
        "latency_ms": 1000,
        "input_tokens": 10,
        "output_tokens": 2,
        "cost_usd": 0.01,
        "bias": bias,
        "evidence_count": 1,
        "error": None,
        "extra": {},
    }


def _write_artifact(root: Path, experiment_id: str = _EXPERIMENT_ID) -> None:
    root.mkdir(parents=True, exist_ok=True)
    pairs = [
        {
            "snapshot_id": "snap_1",
            "as_of": "2026-11-28T09:20:36+00:00",
            "single": _path("bearish"),
            "multi": _path("bearish"),
            "verdict_match": True,
        },
        {
            "snapshot_id": "snap_2",
            "as_of": "2026-11-28T09:20:20+00:00",
            "single": _path("bearish"),
            "multi": _path("unavailable"),
            "verdict_match": False,
        },
    ]
    (root / f"agent_compare_{experiment_id}.json").write_text(
        json.dumps(pairs, ensure_ascii=False), encoding="utf-8"
    )


@pytest.fixture
def artifact_root(tmp_path: Path) -> Path:
    root = tmp_path / "experiments"
    _write_artifact(root)
    return root


def _client(settings: Settings, root: Path) -> Iterator[TestClient]:
    app = create_app(settings)
    # 模拟集成：独立 router 挂在 /api/v1 下（共享的 v1/__init__.py 未被修改）
    app.include_router(experiments.router, prefix="/api/v1")
    app.include_router(experiments.compat_router, prefix="/api/v1")
    app.dependency_overrides[experiments.get_experiment_reader] = lambda: ExperimentArtifactReader(
        root=root
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def client(artifact_root: Path) -> Iterator[TestClient]:
    yield from _client(
        Settings(
            DATABASE_URL="postgresql+psycopg://user:pass@localhost:5432/db",
            REDIS_URL="redis://localhost:6379/0",
            AUTH_ENABLED=False,
        ),
        artifact_root,
    )


@pytest.fixture
def authed_client(artifact_root: Path) -> Iterator[TestClient]:
    yield from _client(
        Settings(
            DATABASE_URL="postgresql+psycopg://user:pass@localhost:5432/db",
            REDIS_URL="redis://localhost:6379/0",
            AUTH_ENABLED=True,
            AUTH_TOKEN="test-token-0123456789abcdef",
        ),
        artifact_root,
    )


class TestAuth:
    def test_requires_token_when_enabled(self, authed_client: TestClient) -> None:
        response = authed_client.get(_BASE)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "COMMON_UNAUTHORIZED"

    def test_accepts_valid_token(self, authed_client: TestClient) -> None:
        response = authed_client.get(
            _BASE, headers={"Authorization": "Bearer test-token-0123456789abcdef"}
        )
        assert response.status_code == 200


class TestList:
    def test_lists_experiments_with_agreement(self, client: TestClient) -> None:
        response = client.get(_BASE, headers={"X-Request-Id": "req_exp"})
        assert response.status_code == 200
        payload = response.json()
        assert payload["meta"]["request_id"] == "req_exp"
        data = payload["data"]
        assert data["total"] == 1
        item = data["items"][0]
        assert item["id"] == _EXPERIMENT_ID
        assert item["origin"] == "OFFLINE_PAIRED_EXPERIMENT"
        assert item["status"] == "AVAILABLE"
        # 只有 1 个有效一致样本 → 样本不足，不排名、不给比率
        assert item["agreement"]["comparable_pairs"] == 1
        assert item["agreement"]["status"] == "INSUFFICIENT_SAMPLE"
        assert item["agreement"]["can_rank"] is False
        assert item["agreement"]["agreement_rate"] is None

    def test_compat_alias(self, client: TestClient) -> None:
        response = client.get("/api/v1/experiments")
        assert response.status_code == 200
        assert response.json()["data"]["total"] == 1


class TestDetail:
    def test_detail_shape(self, client: TestClient) -> None:
        response = client.get(f"{_BASE}/{_EXPERIMENT_ID}")
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["id"] == _EXPERIMENT_ID
        assert data["read_only"] is True
        assert data["source_script"] == "scripts/compare_agents.py"
        assert data["pair_count"] == 2
        assert data["paths"]["single"]["ok_count"] == 2
        assert data["paths"]["single"]["cost_usd"] == "0.02"
        assert data["paths"]["multi"]["total_tokens"] == 24
        assert len(data["pairs"]) == 2
        assert data["pairs"][0]["agreement"] == "AGREE"
        assert data["pairs"][1]["agreement"] == "NOT_COMPARABLE"

    def test_missing_experiment_returns_404(self, client: TestClient) -> None:
        response = client.get(f"{_BASE}/20200101T000000Z")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "COMMON_NOT_FOUND"

    def test_path_traversal_is_404(self, client: TestClient) -> None:
        response = client.get(f"{_BASE}/..%2F..%2Fetc%2Fpasswd")
        assert response.status_code == 404

    def test_corrupt_file_returns_controlled_error(
        self, client: TestClient, artifact_root: Path
    ) -> None:
        (artifact_root / f"agent_compare_{_EXPERIMENT_ID}.json").write_text(
            "broken", encoding="utf-8"
        )
        response = client.get(f"{_BASE}/{_EXPERIMENT_ID}")
        assert response.status_code == 409
        error = response.json()["error"]
        assert error["code"] == "DATA_QUALITY_INVALID"
        assert error["details"]["reason"] == "artifact_invalid_json"
        assert "broken" not in json.dumps(error)
