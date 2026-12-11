"""
端到端集成测试：Signal → Prediction → Evaluation → Metrics

验证完整的评估流程。使用同步栈 + PostgreSQL 事务回滚（与 L-30 一致，无 asyncpg/greenlet）。
"""

import os
from datetime import UTC, timedelta
from datetime import datetime as dt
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

    def test_anomaly_horizons_persist_independently(self, pg_session: Session):
        """真实 PostgreSQL 验证 horizon 分行、样本不足与重复执行幂等。"""
        from aicrypto.infrastructure.database.models.anomaly import AnomalyEvent, AnomalyRule
        from aicrypto.infrastructure.database.models.evaluation import AnomalyEvaluation

        db = pg_session
        detected = dt(2026, 12, 5, 12, 0, tzinfo=UTC)
        as_of = detected + timedelta(days=2)
        symbol = f"ACCEPT{uuid4().hex[:8].upper()}"
        event_id = f"ae_{uuid4().hex}"
        db.add(
            AnomalyRule(
                rule_id="PRICE_PCT_5M",
                rule_version="v1",
                category="PRICE",
                description="acceptance",
                severity="WARN",
                push_mode="AGGREGATE",
                params={},
                asset_overrides={},
                market_type="SPOT",
                enabled=True,
                effective_from=detected,
                created_at=detected,
                change_note="acceptance",
            )
        )
        db.flush()
        db.add(
            AnomalyEvent(
                anomaly_event_id=event_id,
                detected_at=detected,
                symbol=symbol,
                market_type="SPOT",
                rule_id="PRICE_PCT_5M",
                rule_version="v1",
                severity="WARN",
                window_start=detected - timedelta(minutes=5),
                window_end=detected,
                metrics={},
                threshold={},
                direction="UP",
                cooldown_key=event_id,
                fingerprint=event_id,
                revision=0,
                revision_reason="INITIAL_DETERMINISTIC",
                notification_status="PENDING",
            )
        )
        for index in range(50):
            end = detected + timedelta(minutes=5 * index)
            price = Decimal("100") + Decimal(index) / 10
            db.add(
                MarketCandle(
                    exchange="binance",
                    symbol=symbol,
                    market_type="SPOT",
                    timeframe="5m",
                    open_time=end - timedelta(minutes=5),
                    close_time=end,
                    open=price,
                    high=price,
                    low=price,
                    close=price,
                    volume=Decimal("1"),
                    quote_volume=price,
                    trades_count=1,
                    exchange_ts=end,
                    received_at=end,
                    processed_at=end,
                    is_closed=True,
                    source="REST",
                )
            )
        db.flush()
        first = BatchEvaluationService.evaluate_anomaly_rules(
            db, as_of=as_of, horizons=("1h", "4h")
        )
        db.flush()
        rows = list(db.scalars(select(AnomalyEvaluation).where(AnomalyEvaluation.symbol == symbol)))
        assert first["inserted"] == 2
        assert {row.horizon for row in rows} == {"1h", "4h"}
        for row in rows:
            assert row.triggered_count == row.sample_size == row.correct_count == 1
            assert row.accuracy is None
        second = BatchEvaluationService.evaluate_anomaly_rules(
            db, as_of=as_of, horizons=("1h", "4h")
        )
        db.flush()
        assert second["inserted"] == 0
        assert second["updated"] == 2
        assert (
            len(
                list(
                    db.scalars(select(AnomalyEvaluation).where(AnomalyEvaluation.symbol == symbol))
                )
            )
            == 2
        )
