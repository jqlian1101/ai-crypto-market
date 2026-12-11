"""渠道自检响应必须与前端 apiPost 使用的统一信封一致，不发送真实通知。"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient

from aicrypto.api.app import create_app
from aicrypto.api.routers.v1 import notifications
from aicrypto.config.settings import Settings
from aicrypto.infrastructure.database.session import get_db


def test_channel_test_uses_success_envelope(monkeypatch):
    settings = Settings(
        _env_file=None,
        DATABASE_URL="postgresql+psycopg://user:pass@localhost/db",
        REDIS_URL="redis://localhost:6379/0",
        AUTH_ENABLED=False,
    )
    db = MagicMock()
    delivery = AsyncMock(
        return_value=SimpleNamespace(
            status="SUCCESS",
            notification_event_id="test-event",
            error=None,
        )
    )
    monkeypatch.setattr(notifications, "get_settings", lambda: settings)
    monkeypatch.setattr(notifications, "get_redis", lambda _: object())
    monkeypatch.setattr(notifications, "deliver_test", delivery)
    app = create_app(settings)
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/notifications/test?channel=feishu",
            headers={"X-Request-Id": "req_notification_test"},
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["data"] == {
            "status": "SUCCESS",
            "notification_event_id": "test-event",
            "error": None,
        }
        assert payload["meta"]["request_id"] == "req_notification_test"
        delivery.assert_awaited_once()
        db.commit.assert_called_once()
        missing = client.post("/api/v1/notifications/test")
        assert missing.status_code == 400
        assert missing.json()["error"]["code"] == "NOTIFY_CHANNEL_REQUIRED"
        assert delivery.await_count == 1


def _contract_app(monkeypatch, settings):
    app = create_app(settings)
    db = MagicMock()
    app.dependency_overrides[get_db] = lambda: db
    monkeypatch.setattr(notifications, "get_settings", lambda: settings)
    monkeypatch.setattr(notifications, "get_redis", lambda _: object())
    return app, db


def test_dead_letter_redrive_returns_unified_envelope(monkeypatch):
    settings = Settings(
        _env_file=None,
        DATABASE_URL="postgresql+psycopg://user:pass@localhost/db",
        REDIS_URL="redis://localhost:6379/0",
        AUTH_ENABLED=False,
    )
    redrive = AsyncMock(return_value="REPLAYED")
    monkeypatch.setattr(notifications, "replay_dead_letter", redrive)
    app, _ = _contract_app(monkeypatch, settings)

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/notifications/dead-letters/dlq_1/redrive",
            headers={"X-Request-Id": "req_dlq"},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["data"] == {"dead_letter_id": "dlq_1", "result": "REPLAYED"}
    assert payload["meta"]["request_id"] == "req_dlq"
    redrive.assert_awaited_once()


def test_dead_letter_redrive_unknown_id_is_404(monkeypatch):
    settings = Settings(
        _env_file=None,
        DATABASE_URL="postgresql+psycopg://user:pass@localhost/db",
        REDIS_URL="redis://localhost:6379/0",
        AUTH_ENABLED=False,
    )
    monkeypatch.setattr(
        notifications, "replay_dead_letter", AsyncMock(return_value="NOT_FOUND")
    )
    app, _ = _contract_app(monkeypatch, settings)

    with TestClient(app) as client:
        response = client.post("/api/v1/notifications/dead-letters/missing/redrive")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "COMMON_NOT_FOUND"
