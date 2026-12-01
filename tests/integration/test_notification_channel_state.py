"""notification_channel_state 真库测试：约束与默认值在 PostgreSQL 上生效。

事务回滚隔离，不残留数据。
"""

import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from aicrypto.common.clock import now as clock_now
from aicrypto.infrastructure.database.models.notification import NotificationChannelState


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


def _state(channel: str, **overrides) -> NotificationChannelState:
    values = {
        "channel": channel,
        "token_bucket": {"tokens": 10, "capacity": 10, "refill_at": None},
        "updated_at": clock_now(),
    }
    values.update(overrides)
    return NotificationChannelState(**values)


def test_insert_and_read_back_defaults(db_session: Session):
    channel = f"test_{uuid4().hex[:8]}"
    db_session.add(_state(channel))
    db_session.flush()

    row = db_session.get(NotificationChannelState, channel)
    assert row is not None
    assert row.consecutive_failures == 0
    assert row.health == "UNKNOWN"
    assert row.access_token is None


def test_invalid_health_is_rejected_by_check_constraint(db_session: Session):
    channel = f"test_{uuid4().hex[:8]}"
    db_session.add(_state(channel, health="BOGUS"))
    with pytest.raises(IntegrityError, match="notif_channel_state_health"):
        db_session.flush()
    db_session.rollback()


def test_duplicate_channel_is_rejected(db_session: Session):
    channel = f"test_{uuid4().hex[:8]}"
    db_session.add(_state(channel))
    db_session.flush()
    db_session.add(_state(channel))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()
