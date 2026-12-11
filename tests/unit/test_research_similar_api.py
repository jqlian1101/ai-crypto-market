"""相似行情检索用例与 HTTP 契约测试（PRD 6.1 / 31）。

重点锁定：

- **不泄漏未来**：晚于 ``as_of`` 或未收盘的 K 线不参与检索；
- 入参规范化：币种大小写/分隔符、市场类型、周期；
- 缺数据时返回 ``INSUFFICIENT_DATA`` 并给出原因，而不是伪造结果；
- 响应字段与前端预期一致（``matches`` / ``query``）。
"""

from __future__ import annotations

import datetime as dt
import math
from decimal import Decimal
from typing import Any

import pytest

from aicrypto.common.clock import FrozenClock, set_clock
from aicrypto.common.errors import AICryptoError
from aicrypto.services import research

UTC = dt.UTC
NOW = dt.datetime(2026, 12, 1, 0, 0, 0, tzinfo=UTC)
PERIOD = dt.timedelta(hours=1)


class _FakeCandle:
    def __init__(
        self,
        open_time: dt.datetime,
        close: float,
        *,
        volume: float = 100.0,
        is_closed: bool = True,
        symbol: str = "BTCUSDT",
        market_type: str = "SPOT",
        timeframe: str = "1h",
    ) -> None:
        self.open_time = open_time
        self.close_time = open_time + PERIOD
        self.close = Decimal(str(close))
        self.volume = Decimal(str(volume))
        self.is_closed = is_closed
        self.symbol = symbol
        self.market_type = market_type
        self.timeframe = timeframe


class _FakeResult:
    def __init__(self, rows: list[_FakeCandle]) -> None:
        self._rows = rows

    def scalars(self) -> _FakeResult:
        return self

    def __iter__(self) -> Any:
        return iter(self._rows)


class _FakeSession:
    """返回预置 K 线；模拟查询的倒序 + limit（服务层会再反转）。"""

    def __init__(self, rows: list[_FakeCandle], limit: int | None = None) -> None:
        self._rows = rows
        self._limit = limit

    def execute(self, stmt: object) -> _FakeResult:
        limit = getattr(stmt, "_limit", None)
        ordered = sorted(self._rows, key=lambda r: r.open_time, reverse=True)
        if limit is not None:
            ordered = ordered[: int(limit)]
        return _FakeResult(ordered)


def _series(n: int) -> list[_FakeCandle]:
    start = NOW - n * PERIOD
    return [
        _FakeCandle(start + i * PERIOD, 100.0 + i + 5 * math.sin(i / 2)) for i in range(n)
    ]


@pytest.fixture(autouse=True)
def _clock() -> Any:
    set_clock(FrozenClock(NOW))
    yield
    from aicrypto.common.clock import reset_clock

    reset_clock()


def _call(rows: list[_FakeCandle], **overrides: Any) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "symbol": "btc/usdt",
        "market_type": "spot",
        "timeframe": "1h",
        "lookback_days": 30,
        "limit": 20,
        "window_bars": 24,
        "as_of": NOW,
    }
    kwargs.update(overrides)
    return research.similar_research(_FakeSession(rows), **kwargs)  # type: ignore[arg-type]


def test_normalizes_symbol_and_market_type() -> None:
    data = _call(_series(120))
    assert data["query"]["symbol"] == "BTCUSDT"
    assert data["query"]["market_type"] == "SPOT"
    assert data["query"]["timeframe"] == "1h"


def test_returns_matches_with_frontend_contract_fields() -> None:
    data = _call(_series(200))
    assert data["status"] == "OK"
    assert data["matches"]
    first = data["matches"][0]
    assert set(first) == {"id", "symbol", "similarity", "occurred_at", "regime", "summary", "components"}
    assert first["symbol"] == "BTCUSDT"
    assert 0.0 <= first["similarity"] <= 1.0
    assert dt.datetime.fromisoformat(first["occurred_at"]).tzinfo is not None
    # 前端 ResearchWorkbenchView 依赖的 query 回显
    assert data["query"]["lookback_days"] == 30
    assert data["query"]["limit"] == 20


def test_window_ids_are_deterministic() -> None:
    rows = _series(200)
    first = _call(rows)["matches"]
    second = _call(rows)["matches"]
    assert [m["id"] for m in first] == [m["id"] for m in second]
    assert len({m["id"] for m in first}) == len(first)


def test_insufficient_data_is_explicit() -> None:
    data = _call(_series(10))
    assert data["status"] == "INSUFFICIENT_DATA"
    assert data["matches"] == []
    assert data["reason"]
    assert data["query_regime"] is None


def test_unclosed_and_future_candles_are_excluded() -> None:
    rows = _series(200)
    # 构造两根越界 K 线：未收盘 + 未来已收盘
    rows.append(_FakeCandle(NOW, 999.0, is_closed=False))
    rows.append(_FakeCandle(NOW + PERIOD, 999.0, is_closed=True))
    data = _call(rows)
    # 越界行被 services 层兜底丢弃：参与检索的根数不超过 as_of 之前的数量
    assert data["candles_considered"] <= 200
    for match in data["matches"]:
        assert dt.datetime.fromisoformat(match["occurred_at"]) <= NOW


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"symbol": "!!"}, "symbol"),
        ({"market_type": "DUMMY"}, "market_type"),
        ({"timeframe": "1m"}, "timeframe"),
        ({"lookback_days": 0}, "lookback_days"),
        ({"limit": 0}, "limit"),
        ({"window_bars": 1}, "window_bars"),
    ],
)
def test_invalid_parameters_are_rejected(overrides: dict[str, Any], message: str) -> None:
    with pytest.raises(AICryptoError) as excinfo:
        _call(_series(120), **overrides)
    assert message in str(excinfo.value.details) or message in excinfo.value.message


def test_algorithm_info_is_transparent() -> None:
    data = _call(_series(200))
    algorithm = data["algorithm"]
    assert algorithm["formula_version"]
    assert sum(algorithm["weights"].values()) == pytest.approx(1.0)
    assert algorithm["overlap_suppression"] is True
    assert data["disclaimer"]


def test_no_matches_status_has_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    from aicrypto.domain.research import similarity

    monkeypatch.setattr(similarity, "DEFAULT_MIN_SIMILARITY", 1.0)
    monkeypatch.setattr(research, "DEFAULT_MIN_SIMILARITY", 1.0)
    data = _call(_series(200))
    if not data["matches"]:
        assert data["status"] == "NO_MATCHES"
        assert data["reason"]


# --------------------------------------------------------------------------
# HTTP 契约：路由注册 + 鉴权 + 参数校验（不连数据库）
# --------------------------------------------------------------------------


def test_route_is_registered() -> None:
    from aicrypto.api.routers.v1 import research as research_router

    paths = {route.path for route in research_router.router.routes}
    assert "/research/similar" in paths


def test_openapi_contract_declares_research_similar() -> None:
    from aicrypto.api.app import create_app
    from aicrypto.config.settings import Settings

    settings = Settings(
        _env_file=None,
        DATABASE_URL="postgresql+psycopg://user:pass@localhost:5432/db",
        REDIS_URL="redis://localhost:6379/0",
        AUTH_ENABLED=False,
    )
    schema = create_app(settings).openapi()
    operation = schema["paths"]["/api/v1/research/similar"]["get"]
    params = {param["name"] for param in operation["parameters"]}
    assert {"symbol", "lookback_days", "limit", "market_type", "timeframe", "window_bars"} <= params
    assert "ResearchSimilarPayload" in schema["components"]["schemas"]


def test_requires_auth_when_enabled() -> None:
    from fastapi.testclient import TestClient

    from aicrypto.api.app import create_app
    from aicrypto.config.settings import Settings

    settings = Settings(
        _env_file=None,
        DATABASE_URL="postgresql+psycopg://user:pass@localhost:5432/db",
        REDIS_URL="redis://localhost:6379/0",
        AUTH_ENABLED=True,
        AUTH_TOKEN="test-token-0123456789abcdef",
    )
    app = create_app(settings)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/api/v1/research/similar?symbol=BTCUSDT")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "COMMON_UNAUTHORIZED"


def test_query_validation_rejects_bad_params() -> None:
    from fastapi.testclient import TestClient

    from aicrypto.api.app import create_app
    from aicrypto.config.settings import Settings

    settings = Settings(
        _env_file=None,
        DATABASE_URL="postgresql+psycopg://user:pass@localhost:5432/db",
        REDIS_URL="redis://localhost:6379/0",
        AUTH_ENABLED=False,
    )
    app = create_app(settings)
    with TestClient(app, raise_server_exceptions=False) as client:
        # window_bars 超出契约范围 → 422（在进入数据库依赖之前就被拒绝）
        response = client.get(
            "/api/v1/research/similar?symbol=BTCUSDT&window_bars=1"
        )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "COMMON_VALIDATION_FAILED"
