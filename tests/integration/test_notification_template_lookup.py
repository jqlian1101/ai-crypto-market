"""模板读取（get_latest_body）真库测试：按 max(version) 取最新，且按渠道隔离。

事务回滚隔离，不残留数据。
"""

import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from aicrypto.common.clock import now as clock_now
from aicrypto.infrastructure.database.models.notification import NotificationTemplate
from aicrypto.infrastructure.notifications.templates import get_latest_body


@pytest.fixture
def db_session():
    url = os.getenv("ANALYSIS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("设置 ANALYSIS_TEST_DATABASE_URL 以执行 PostgreSQL 集成测试")
    engine = create_engine(url)
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(connection, expire_on_commit=False, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()
        engine.dispose()


def _tpl(key: str, channel: str, version: int, body: str) -> NotificationTemplate:
    return NotificationTemplate(
        template_key=key,
        channel=channel,
        version=version,
        body=body,
        created_at=clock_now(),
    )


def test_returns_none_when_absent(db_session: Session):
    assert get_latest_body(db_session, f"missing_{uuid4().hex[:8]}", "feishu") is None


def test_returns_highest_version(db_session: Session):
    key = f"tpl_{uuid4().hex[:8]}"
    db_session.add_all(
        [
            _tpl(key, "feishu", 1, "old"),
            _tpl(key, "feishu", 3, "new"),
            _tpl(key, "feishu", 2, "mid"),
        ]
    )
    db_session.flush()
    assert get_latest_body(db_session, key, "feishu") == "new"


def test_channels_are_isolated(db_session: Session):
    key = f"tpl_{uuid4().hex[:8]}"
    db_session.add_all(
        [_tpl(key, "feishu", 1, "feishu-body"), _tpl(key, "wecom_app", 5, "wecom-body")]
    )
    db_session.flush()
    assert get_latest_body(db_session, key, "feishu") == "feishu-body"
    assert get_latest_body(db_session, key, "wecom_app") == "wecom-body"
