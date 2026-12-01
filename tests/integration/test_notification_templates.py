"""notification_templates 真库测试：版本主键与约束在 PostgreSQL 上生效。

事务回滚隔离，不残留数据。
"""

import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from aicrypto.common.clock import now as clock_now
from aicrypto.infrastructure.database.models.notification import NotificationTemplate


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


def _tpl(key: str, channel: str, version: int, body: str = "hello") -> NotificationTemplate:
    return NotificationTemplate(
        template_key=key,
        channel=channel,
        version=version,
        body=body,
        created_at=clock_now(),
    )


def test_versions_coexist_and_latest_is_max(db_session: Session):
    key = f"tpl_{uuid4().hex[:8]}"
    db_session.add_all(
        [
            _tpl(key, "feishu", 1, "v1"),
            _tpl(key, "feishu", 2, "v2"),
        ]
    )
    db_session.flush()

    latest = db_session.scalar(
        select(NotificationTemplate.body)
        .where(NotificationTemplate.template_key == key, NotificationTemplate.channel == "feishu")
        .order_by(NotificationTemplate.version.desc())
        .limit(1)
    )
    assert latest == "v2"
    assert db_session.scalar(select(func.count()).select_from(NotificationTemplate).where(
        NotificationTemplate.template_key == key
    )) == 2


def test_same_key_can_differ_by_channel(db_session: Session):
    key = f"tpl_{uuid4().hex[:8]}"
    db_session.add_all([_tpl(key, "feishu", 1), _tpl(key, "wecom_app", 1)])
    db_session.flush()  # 不同渠道同版本号应允许共存


def test_duplicate_version_is_rejected(db_session: Session):
    key = f"tpl_{uuid4().hex[:8]}"
    db_session.add(_tpl(key, "feishu", 1))
    db_session.flush()
    db_session.add(_tpl(key, "feishu", 1))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_unknown_channel_is_rejected(db_session: Session):
    key = f"tpl_{uuid4().hex[:8]}"
    db_session.add(_tpl(key, "sms", 1))
    with pytest.raises(IntegrityError, match="notif_templates_channel"):
        db_session.flush()
    db_session.rollback()


def test_empty_body_is_rejected(db_session: Session):
    key = f"tpl_{uuid4().hex[:8]}"
    db_session.add(_tpl(key, "feishu", 1, body=""))
    with pytest.raises(IntegrityError, match="notif_templates_body"):
        db_session.flush()
    db_session.rollback()
