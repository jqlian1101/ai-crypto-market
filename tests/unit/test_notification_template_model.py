"""notification_templates 模型结构测试（PRD 30.6 / 22.7）。"""

from aicrypto.infrastructure.database.models.notification import (
    NOTIFICATION_CHANNELS,
    NotificationTemplate,
)


def test_table_name_and_composite_primary_key():
    table = NotificationTemplate.__table__
    assert table.name == "notification_templates"
    assert [c.name for c in table.primary_key.columns] == ["template_key", "channel", "version"]


def test_columns_and_nullability():
    cols = {c.name: c for c in NotificationTemplate.__table__.columns}
    assert set(cols) == {"template_key", "channel", "version", "body", "created_at"}
    assert cols["body"].nullable is False
    assert cols["created_at"].nullable is False


def test_channel_check_uses_shared_channel_list():
    table = NotificationTemplate.__table__
    check = next(c for c in table.constraints if c.name == "notif_templates_channel")
    text = str(check.sqltext)
    for channel in NOTIFICATION_CHANNELS:
        assert channel in text
