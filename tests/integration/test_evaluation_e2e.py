"""
端到端集成测试：Signal → Prediction → Evaluation → Metrics

验证完整的评估流程。使用同步栈 + PostgreSQL 事务回滚（与 L-30 一致，无 asyncpg/greenlet）。
"""

import os
from datetime import datetime as dt
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from aicrypto.common.clock import now as clock_now
from aicrypto.infrastructure.database.models.evaluation import (
    Prediction,
    PredictionEvaluation,
    Signal,
)
from aicrypto.infrastructure.database.models.market import MarketCandle
from aicrypto.infrastructure.database.models.report import AnalysisRunRecord
from aicrypto.infrastructure.logging import get_logger
from aicrypto.services.batch_evaluation import BatchEvaluationService
from aicrypto.services.evaluation_api import EvaluationApiService

logger = get_logger(__name__)


@pytest.fixture
def pg_session():
    """PostgreSQL 事务回滚 session。表结构由 alembic 迁移提供，结束时整体回滚。"""
    url = os.getenv("ANALYSIS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("设置 ANALYSIS_TEST_DATABASE_URL 以执行 PostgreSQL 集成测试")
    engine = create_engine(url)
    connection = engine.connect()
    transaction = connection.begin()
    db = Session(connection, expire_on_commit=False, join_transaction_mode="create_savepoint")
    try:
        yield db
    finally:
        db.close()
        transaction.rollback()
        connection.close()
        engine.dispose()


def _make_analysis_run(db: Session, created_at: dt) -> str:
    """创建满足 predictions.analysis_run_id 外键的父 analysis_runs 记录。"""
    run_id = f"run_{uuid4().hex[:12]}"
    db.add(
        AnalysisRunRecord(
            run_id=run_id,
            analysis_id=f"analysis_{uuid4().hex[:8]}",
            symbol="BTCUSDT",
            market_type="SPOT",
            trigger="MANUAL",
            created_at=created_at,
        )
    )
    db.flush()
    return run_id


class TestEvaluationEndToEnd:
    """端到端集成测试"""

    def test_complete_evaluation_flow(self, pg_session: Session):
        """
        完整流程验证

        1. 创建 Signal（基准价冻结）
        2. 创建 Prediction（基于 Signal）
        3. 创建 MarketCandle（终点行情）
        4. 运行批量评估
        5. 验证评估结果
        6. 验证 API 查询
        """
        db = pg_session

        # ====== 阶段 1：创建测试数据 ======
        signal_id = f"sig_{uuid4().hex[:12]}"
        prediction_id = f"pred_{uuid4().hex[:12]}"
        snapshot_id = f"snap_{uuid4().hex[:12]}"

        now = clock_now()
        window_start = now - timedelta(hours=1)
        window_end = now - timedelta(minutes=1)  # 已到期，批量评估才会处理

        # 1a. 创建 Signal（基准价冻结）
        signal = Signal(
            signal_id=signal_id,
            snapshot_id=snapshot_id,
            rule_id="TEST_RULE_001",
            published_at=window_start,
            signal_window_start=window_start,
            signal_window_end=window_end,
            prediction_window_start=window_start,
            prediction_window_end=window_end,
            symbol="BTCUSDT",
            market_type="SPOT",
            reference_price=Decimal("42000.00"),
            reference_price_at=window_start,
            reference_price_source="market_trades",
            direction="UP",
            confidence=Decimal("0.75"),
            # JSON 列不接受 Decimal，持久化时使用 float
            scenario_probabilities={"UP": 0.6, "DOWN": 0.3, "FLAT": 0.1},
            price_target=Decimal("43000.00"),
            price_interval_lower=Decimal("41500.00"),
            price_interval_upper=Decimal("44500.00"),
            created_at=now,
            updated_at=now,
        )
        db.add(signal)

        # 1b. 创建 Prediction（基于 Signal 的基准价）
        prediction = Prediction(
            prediction_id=prediction_id,
            analysis_run_id=_make_analysis_run(db, now),
            signal_ids=[signal_id],
            published_at=window_start,
            symbol="BTCUSDT",
            market_type="SPOT",
            prediction_window_start=window_start,
            prediction_window_end=window_end,
            direction="UP",
            confidence=Decimal("0.75"),
            probability_up=Decimal("0.6"),
            probability_down=Decimal("0.3"),
            probability_flat=Decimal("0.1"),
            price_target=Decimal("43000.00"),
            price_interval_lower=Decimal("41500.00"),
            price_interval_upper=Decimal("44500.00"),
            reference_price=Decimal("42000.00"),
            reference_price_at=window_start,
            expiry_at=window_end,
            is_expired=False,
            evaluation_status="PENDING",
            created_at=now,
            updated_at=now,
        )
        db.add(prediction)

        # 1c. 创建终点行情（1m K线）
        endpoint_candle = MarketCandle(
            exchange="binance",
            market_type="SPOT",
            symbol="BTCUSDT",
            timeframe="1m",
            open_time=window_end - timedelta(minutes=1),
            close_time=window_end,
            open=Decimal("41950.00"),
            high=Decimal("43500.00"),
            low=Decimal("41800.00"),
            close=Decimal("43200.00"),  # 收盘在预测区间内，且上升
            volume=Decimal("100.5"),
            quote_volume=Decimal("4316000.00"),
            trades_count=1000,
            taker_buy_base_volume=Decimal("50.2"),
            taker_buy_quote_volume=Decimal("2158000.00"),
            exchange_ts=window_end,
            received_at=window_end,
            processed_at=window_end,
            is_closed=True,
            source="REST",
        )
        db.add(endpoint_candle)
        db.commit()

        # ====== 阶段 2：运行批量评估 ======
        logger.info("Starting batch evaluation...")
        stats = BatchEvaluationService.evaluate_batch(db, limit=100, as_of=now)

        assert stats["evaluated"] > 0, "Should have evaluated predictions"
        assert stats["failed"] == 0, "Should have no failures"

        # ====== 阶段 3：验证评估结果 ======
        eval_result = db.execute(
            select(PredictionEvaluation).where(PredictionEvaluation.prediction_id == prediction_id)
        ).scalar_one_or_none()

        assert eval_result is not None, "Should have created evaluation result"
        assert eval_result.is_valid, "Evaluation should be valid"

        # UP 预测，收盘 43200 > 基准 42000，确实上升
        assert eval_result.direction_is_correct, "Should have predicted correctly (UP)"
        assert eval_result.direction_actual_label == "UP", "Actual direction should be UP"

        # 收盘 43200 在区间 [41500, 44500] 内
        assert eval_result.interval_is_hit, "Closing price should be within interval"

        # 三分类概率完整，Brier 应有效
        assert eval_result.brier_is_valid, "Brier should be valid"
        assert eval_result.brier_score is not None, "Brier score should be calculated"

        # ====== 阶段 4：验证 API 查询 ======
        summary = EvaluationApiService.get_evaluation_summary(db)
        assert summary["total_predictions"] >= 1, "Should have at least 1 prediction"
        assert summary["evaluated"] >= 1, "Should have at least 1 evaluated prediction"

        # 规则有效性排名走 anomaly_evaluations 表，本用例不造数据，仅验证调用不报错
        EvaluationApiService.get_rule_effectiveness_ranking(db, limit=10)

    def test_evaluation_with_multiple_scenarios(self):
        """
        多场景评估测试

        验证：
        1. 预测正确的情况
        2. 预测错误的情况
        3. 数据缺失的情况
        4. 聚合结果正确
        """
        logger.info("Testing multiple evaluation scenarios...")
        # TODO: 实现多场景测试
