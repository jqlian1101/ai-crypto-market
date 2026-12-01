"""notification_channel_state 模型结构测试（PRD 30.6 / 22.7）。"""

from aicrypto.infrastructure.database.models.notification import (
    NOTIFICATION_CHANNEL_HEALTH,
    NotificationChannelState,
)


def _table():
    return NotificationChannelState.__table__


def test_table_name_and_primary_key():
    table = _table()
    assert table.name == "notification_channel_state"
    assert [c.name for c in table.primary_key.columns] == ["channel"]


def test_required_columns_match_spec():
    cols = {c.name: c for c in _table().columns}
    expected = {
        "channel",
        "token_bucket",
        "access_token",
        "access_token_expires_at",
        "consecutive_failures",
        "last_error",
        "last_success_at",
        "health",
        "updated_at",
    }
    assert set(cols) == expected

    assert cols["token_bucket"].nullable is False
    assert cols["consecutive_failures"].nullable is False
    assert cols["health"].nullable is False
    assert cols["updated_at"].nullable is False
    # 可空：从未换过 token / 从未成功过
    assert cols["access_token"].nullable is True
    assert cols["access_token_expires_at"].nullable is True
    assert cols["last_success_at"].nullable is True


def test_health_check_constraint_matches_spec():
    checks = [c for c in _table().constraints if c.__class__.__name__ == "CheckConstraint"]
    names = {c.name for c in checks}
    assert "notif_channel_state_health" in names
    sqltext = next(c for c in checks if c.name == "notif_channel_state_health")
    text = str(sqltext.sqltext)
    for state in ("HEALTHY", "DEGRADED", "UNAVAILABLE", "UNKNOWN"):
        assert state in text


def test_health_constants_match_check_values():
    assert set(NOTIFICATION_CHANNEL_HEALTH) == {"HEALTHY", "DEGRADED", "UNAVAILABLE", "UNKNOWN"}
