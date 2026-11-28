"""
预测管理与信号注册的集成测试

验证内容：
- 信号注册与基准价冻结
- 预测登记与生命周期
- 过期判定与评估状态转换
"""

import pytest
from datetime import datetime as dt, timedelta
from decimal import Decimal
from sqlalchemy.ext.asyncio import AsyncSession

from aicrypto.infrastructure.database.models.evaluation import Prediction, Signal
from aicrypto.infrastructure.database.models.market import Trade
from aicrypto.services.prediction_manager import PredictionManager
from aicrypto.services.signal_manager import SignalManager


@pytest.mark.asyncio
async def test_register_signal_freezes_reference_price(db_session: AsyncSession):
    """信号注册应冻结基准价 P0（PRD 33.2）"""
    symbol = "BTCUSDT"
    market_type = "USDM_FUTURES"
    published_at = dt.utcnow()

    # 创建基准价数据：在发布时刻前 2 秒的成交
    trade_time = published_at - timedelta(seconds=2)
    trade = Trade(
        trade_id=f"trade_{symbol}_{trade_time.timestamp()}",
        exchange="binance",
        symbol=symbol,
        market_type=market_type,
        price=Decimal("42000.50"),
        quantity=Decimal("1.0"),
        taker_side="BUY",
        trade_time=trade_time,
        received_at=trade_time,
    )
    db_session.add(trade)
    await db_session.flush()

    # 注册信号
    signal = await SignalManager.register_signal(
        db_session,
        snapshot_id="snap_001",
        rule_id="PRICE_CRIT",
        symbol=symbol,
        market_type=market_type,
        direction="UP",
        confidence=Decimal("0.75"),
        published_at=published_at,
    )

    # 验证基准价已冻结
    assert signal.reference_price == Decimal("42000.50")
    assert signal.reference_price_at == trade_time
    assert signal.reference_price_source == "market_trades"


@pytest.mark.asyncio
async def test_register_signal_validates_staleness(db_session: AsyncSession):
    """基准价新鲜度超过 5 秒时应警告（PRD 33.2）"""
    symbol = "ETHUSDT"
    market_type = "SPOT"
    published_at = dt.utcnow()

    # 创建陈旧的成交（超过 5 秒）
    trade_time = published_at - timedelta(seconds=7)
    trade = Trade(
        trade_id=f"trade_{symbol}_{trade_time.timestamp()}",
        exchange="binance",
        symbol=symbol,
        market_type=market_type,
        price=Decimal("2500.00"),
        quantity=Decimal("10.0"),
        taker_side="SELL",
        trade_time=trade_time,
        received_at=trade_time,
    )
    db_session.add(trade)
    await db_session.flush()

    # 注册信号（应发出警告但成功）
    signal = await SignalManager.register_signal(
        db_session,
        snapshot_id="snap_002",
        rule_id="PRICE_EXTREME",
        symbol=symbol,
        market_type=market_type,
        direction="DOWN",
        published_at=published_at,
    )

    # 信号仍应成功创建（警告已在日志中）
    assert signal.signal_id is not None
    assert signal.reference_price_source == "market_trades"


@pytest.mark.asyncio
async def test_register_prediction(db_session: AsyncSession, mock_analysis_run):
    """应成功登记预测"""
    expiry_at = dt.utcnow() + timedelta(hours=1)

    prediction = await PredictionManager.register_prediction(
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


@pytest.mark.asyncio
async def test_mark_expired_predictions(db_session: AsyncSession, mock_analysis_run):
    """应标记已到期的预测"""
    now = dt.utcnow()

    # 创建已到期的预测
    pred1 = await PredictionManager.register_prediction(
        db_session,
        analysis_run_id=mock_analysis_run.run_id,
        symbol="BTCUSDT",
        market_type="USDM_FUTURES",
        direction="UP",
        expiry_at=now - timedelta(minutes=1),
    )

    # 创建未到期的预测
    pred2 = await PredictionManager.register_prediction(
        db_session,
        analysis_run_id=mock_analysis_run.run_id,
        symbol="ETHUSDT",
        market_type="SPOT",
        direction="DOWN",
        expiry_at=now + timedelta(hours=1),
    )

    await db_session.commit()

    # 标记过期
    expired_count = await PredictionManager.mark_expired(db_session, as_of=now)

    assert expired_count == 1

    # 验证标记
    await db_session.refresh(pred1)
    await db_session.refresh(pred2)
    assert pred1.is_expired is True
    assert pred2.is_expired is False


@pytest.mark.asyncio
async def test_get_pending_evaluations(db_session: AsyncSession, mock_analysis_run):
    """应获取待评估的预测列表"""
    now = dt.utcnow()

    # 创建多条待评估预测
    for i in range(3):
        await PredictionManager.register_prediction(
            db_session,
            analysis_run_id=mock_analysis_run.run_id,
            symbol=f"BTC{'ETH' if i % 2 else 'USDT'}",
            market_type="USDM_FUTURES",
            direction="UP",
            expiry_at=now - timedelta(minutes=i + 1),
        )

    await db_session.commit()

    # 标记为过期
    await PredictionManager.mark_expired(db_session, as_of=now)
    await db_session.commit()

    # 获取待评估
    pending = await PredictionManager.get_pending_evaluations(db_session, limit=10)

    assert len(pending) == 3
    assert all(p.is_expired for p in pending)
    assert all(p.evaluation_status == "PENDING" for p in pending)


@pytest.mark.asyncio
async def test_update_evaluation_status(db_session: AsyncSession, mock_analysis_run):
    """应更新预测评估状态"""
    prediction = await PredictionManager.register_prediction(
        db_session,
        analysis_run_id=mock_analysis_run.run_id,
        symbol="BTCUSDT",
        market_type="USDM_FUTURES",
        direction="UP",
        expiry_at=dt.utcnow() - timedelta(minutes=1),
    )

    await db_session.commit()

    # 更新为评估中
    updated = await PredictionManager.update_evaluation_status(
        db_session, prediction.prediction_id, "EVALUATING"
    )

    assert updated.evaluation_status == "EVALUATING"

    # 更新为已完成
    updated = await PredictionManager.update_evaluation_status(
        db_session, prediction.prediction_id, "COMPLETED"
    )

    assert updated.evaluation_status == "COMPLETED"


@pytest.mark.asyncio
async def test_skip_prediction_with_reason(db_session: AsyncSession, mock_analysis_run):
    """应记录跳过原因"""
    prediction = await PredictionManager.register_prediction(
        db_session,
        analysis_run_id=mock_analysis_run.run_id,
        symbol="BTCUSDT",
        market_type="USDM_FUTURES",
        direction="UP",
        expiry_at=dt.utcnow(),
    )

    await db_session.commit()

    # 标记为跳过，附带原因
    updated = await PredictionManager.update_evaluation_status(
        db_session,
        prediction.prediction_id,
        "SKIPPED",
        skip_reason="SKIPPED_NO_BASE",
    )

    assert updated.evaluation_status == "SKIPPED"
    assert updated.evaluation_skip_reason == "SKIPPED_NO_BASE"


@pytest.mark.asyncio
async def test_signal_reference_price_constraints(db_session: AsyncSession):
    """信号的参考价约束验证"""
    symbol = "BTCUSDT"
    market_type = "USDM_FUTURES"
    published_at = dt.utcnow()

    # 创建基准价
    trade = Trade(
        trade_id=f"trade_{symbol}_ref",
        exchange="binance",
        symbol=symbol,
        market_type=market_type,
        price=Decimal("42500.00"),
        quantity=Decimal("0.5"),
        taker_side="BUY",
        trade_time=published_at - timedelta(seconds=1),
        received_at=published_at - timedelta(seconds=1),
    )
    db_session.add(trade)
    await db_session.flush()

    # 注册信号
    signal = await SignalManager.register_signal(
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

    # 验证区间是否被冻结
    assert signal.price_interval_lower == Decimal("42000.00")
    assert signal.price_interval_upper == Decimal("43000.00")
    # 评估时这些值不应被修改
