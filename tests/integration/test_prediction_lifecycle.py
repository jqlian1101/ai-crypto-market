"""
预测管理与信号注册的集成测试

验证内容：
- 信号注册与基准价冻结
- 预测登记与生命周期
- 过期判定与评估状态转换

同步栈 + PostgreSQL 事务回滚（与 L-30 一致，无 asyncpg/greenlet）。
"""

import os
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from aicrypto.common.clock import now as clock_now
from aicrypto.infrastructure.database.models.market import MarketTrade
from aicrypto.infrastructure.database.models.report import AnalysisRunRecord
from aicrypto.services.prediction_manager import PredictionManager
from aicrypto.services.signal_manager import SignalManager


@pytest.fixture
def db_session():
    """PostgreSQL 事务回滚 session。表结构由 alembic 迁移提供，结束时整体回滚。"""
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


def _make_trade(
    *,
    symbol: str,
    market_type: str,
    price: Decimal,
    quantity: Decimal,
    trade_time,
    is_taker_buy: bool,
) -> MarketTrade:
    """按 MarketTrade 真实列构造成交行（trade_id 为 BigInteger，quote_quantity 必填）。"""
    return MarketTrade(
        exchange="binance",
        market_type=market_type,
        symbol=symbol,
        trade_id=uuid4().int % (2**62),
        price=price,
        quantity=quantity,
        quote_quantity=price * quantity,
        is_taker_buy=is_taker_buy,
        exchange_ts=trade_time,
        received_at=trade_time,
    )


@pytest.fixture
def mock_analysis_run(db_session: Session):
    """满足 predictions.analysis_run_id 外键的父记录。"""
    run = AnalysisRunRecord(
        run_id=f"run_{uuid4().hex[:12]}",
        analysis_id=f"analysis_{uuid4().hex[:8]}",
        symbol="BTCUSDT",
        market_type="SPOT",
        trigger="MANUAL",
        created_at=clock_now(),
    )
    db_session.add(run)
    db_session.flush()
    return run


def test_register_signal_freezes_reference_price(db_session: Session):
    """信号注册应冻结基准价 P0（PRD 33.2）"""
    symbol = "BTCUSDT"
    market_type = "USDM_FUTURES"
    published_at = clock_now()

    # 创建基准价数据：在发布时刻前 2 秒的成交
    trade_time = published_at - timedelta(seconds=2)
    trade = _make_trade(
        symbol=symbol,
        market_type=market_type,
        price=Decimal("42000.50"),
        quantity=Decimal("1.0"),
        trade_time=trade_time,
        is_taker_buy=True,
    )
    db_session.add(trade)
    db_session.flush()

    signal = SignalManager.register_signal(
        db_session,
        snapshot_id="snap_001",
        rule_id="PRICE_CRIT",
        symbol=symbol,
        market_type=market_type,
        direction="UP",
        confidence=Decimal("0.75"),
        published_at=published_at,
    )

    assert signal.reference_price == Decimal("42000.50")
    assert signal.reference_price_at == trade_time
    assert signal.reference_price_source == "market_trades"


def test_register_signal_rejects_stale_reference_price(db_session: Session):
    """基准价须在发布前 5 秒内；超过窗口则拒绝登记（PRD 33.2，搜索窗口 REFERENCE_PRICE_MAX_STALENESS_SECONDS）"""
    symbol = "ETHUSDT"
    market_type = "SPOT"
    published_at = clock_now()

    # 创建陈旧的成交（超过 5 秒）
    trade_time = published_at - timedelta(seconds=7)
    trade = _make_trade(
        symbol=symbol,
        market_type=market_type,
        price=Decimal("2500.00"),
        quantity=Decimal("10.0"),
        trade_time=trade_time,
        is_taker_buy=False,
    )
    db_session.add(trade)
    db_session.flush()

    # 7 秒前的成交超出 5 秒窗口，查不到基准价，登记必须失败
    with pytest.raises(ValueError, match="Cannot get reference price"):
        SignalManager.register_signal(
            db_session,
            snapshot_id="snap_002",
            rule_id="PRICE_EXTREME",
            symbol=symbol,
            market_type=market_type,
            direction="DOWN",
            published_at=published_at,
        )


def test_prediction_reference_price_filters_unavailable_trades(db_session: Session):
    """未来、迟到及非正价成交不能覆盖发布时可用的有效基准价。"""
    from aicrypto.services.reference_price import get_reference_price

    published = clock_now()
    symbol = f"REF{uuid4().hex[:12].upper()}"
    valid_at = published - timedelta(seconds=2)
    for price, exchange_at, received_at in [
        (Decimal("100"), valid_at, valid_at),
        (Decimal("200"), published + timedelta(seconds=1), published),
        (Decimal("300"), published - timedelta(seconds=8), published),
        (Decimal("400"), published, published + timedelta(seconds=1)),
        (Decimal("0"), published, published),
    ]:
        trade = _make_trade(
            symbol=symbol,
            market_type="SPOT",
            price=price,
            quantity=Decimal("1"),
            trade_time=exchange_at,
            is_taker_buy=True,
        )
        trade.received_at = received_at
        db_session.add(trade)
    db_session.flush()
    reference = get_reference_price(
        db_session,
        symbol=symbol,
        market_type="SPOT",
        published_at=published,
    )
    assert reference is not None
    assert reference.price == Decimal("100")


def test_register_prediction(db_session: Session, mock_analysis_run):
    """应成功登记预测"""
    expiry_at = clock_now() + timedelta(hours=1)

    prediction = PredictionManager.register_prediction(
        db_session,
        analysis_run_id=mock_analysis_run.run_id,
        symbol="BTCUSDT",
        market_type="USDM_FUTURES",
        direction="UP",
        confidence=Decimal("0.80"),
        probability_up=Decimal("0.65"),
        probability_down=Decimal("0.25"),
        probability_flat=Decimal("0.10"),
        expiry_at=expiry_at,
    )

    assert prediction.prediction_id is not None
    assert prediction.direction == "UP"
    assert prediction.evaluation_status == "PENDING"
    assert prediction.is_expired is False


def test_mark_expired_predictions(db_session: Session, mock_analysis_run):
    """应标记已到期的预测"""
    now = clock_now()

    # 创建已到期的预测
    pred1 = PredictionManager.register_prediction(
        db_session,
        analysis_run_id=mock_analysis_run.run_id,
        symbol="BTCUSDT",
        market_type="USDM_FUTURES",
        direction="UP",
        expiry_at=now - timedelta(minutes=1),
    )

    # 创建未到期的预测
    pred2 = PredictionManager.register_prediction(
        db_session,
        analysis_run_id=mock_analysis_run.run_id,
        symbol="ETHUSDT",
        market_type="SPOT",
        direction="DOWN",
        expiry_at=now + timedelta(hours=1),
    )

    db_session.commit()

    expired_count = PredictionManager.mark_expired(db_session, as_of=now)

    assert expired_count == 1

    db_session.refresh(pred1)
    db_session.refresh(pred2)
    assert pred1.is_expired is True
    assert pred2.is_expired is False


def test_get_pending_evaluations(db_session: Session, mock_analysis_run):
    """应获取待评估的预测列表"""
    now = clock_now()

    # 创建多条待评估预测
    for i in range(3):
        PredictionManager.register_prediction(
            db_session,
            analysis_run_id=mock_analysis_run.run_id,
            symbol=f"BTC{'ETH' if i % 2 else 'USDT'}",
            market_type="USDM_FUTURES",
            direction="UP",
            expiry_at=now - timedelta(minutes=i + 1),
        )

    db_session.commit()

    PredictionManager.mark_expired(db_session, as_of=now)
    db_session.commit()

    pending = PredictionManager.get_pending_evaluations(db_session, limit=10)

    assert len(pending) == 3
    assert all(p.is_expired for p in pending)
    assert all(p.evaluation_status == "PENDING" for p in pending)


def test_update_evaluation_status(db_session: Session, mock_analysis_run):
    """应更新预测评估状态"""
    prediction = PredictionManager.register_prediction(
        db_session,
        analysis_run_id=mock_analysis_run.run_id,
        symbol="BTCUSDT",
        market_type="USDM_FUTURES",
        direction="UP",
        expiry_at=clock_now() - timedelta(minutes=1),
    )

    db_session.commit()

    updated = PredictionManager.update_evaluation_status(
        db_session, prediction.prediction_id, "EVALUATING"
    )
    assert updated.evaluation_status == "EVALUATING"

    updated = PredictionManager.update_evaluation_status(
        db_session, prediction.prediction_id, "COMPLETED"
    )
    assert updated.evaluation_status == "COMPLETED"


def test_skip_prediction_with_reason(db_session: Session, mock_analysis_run):
    """应记录跳过原因"""
    prediction = PredictionManager.register_prediction(
        db_session,
        analysis_run_id=mock_analysis_run.run_id,
        symbol="BTCUSDT",
        market_type="USDM_FUTURES",
        direction="UP",
        expiry_at=clock_now(),
    )

    db_session.commit()

    updated = PredictionManager.update_evaluation_status(
        db_session,
        prediction.prediction_id,
        "SKIPPED",
        skip_reason="SKIPPED_NO_BASE",
    )

    assert updated.evaluation_status == "SKIPPED"
    assert updated.evaluation_skip_reason == "SKIPPED_NO_BASE"


def test_signal_reference_price_constraints(db_session: Session):
    """信号的参考价约束验证"""
    symbol = "BTCUSDT"
    market_type = "USDM_FUTURES"
    published_at = clock_now()

    trade = _make_trade(
        symbol=symbol,
        market_type=market_type,
        price=Decimal("42500.00"),
        quantity=Decimal("0.5"),
        trade_time=published_at - timedelta(seconds=1),
        is_taker_buy=True,
    )
    db_session.add(trade)
    db_session.flush()

    signal = SignalManager.register_signal(
        db_session,
        snapshot_id="snap_ref",
        rule_id="TEST_RULE",
        symbol=symbol,
        market_type=market_type,
        direction="UP",
        price_interval_lower=Decimal("42000.00"),
        price_interval_upper=Decimal("43000.00"),
        published_at=published_at,
    )

    assert signal.price_interval_lower == Decimal("42000.00")
    assert signal.price_interval_upper == Decimal("43000.00")
