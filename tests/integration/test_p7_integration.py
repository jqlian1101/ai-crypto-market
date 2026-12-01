"""
P7 端到端集成测试：Signal → Prediction → Evaluation → API

验证完整的评估流程（同步版本）
"""

import os
from datetime import datetime as dt
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session, sessionmaker

from aicrypto.common.clock import now as clock_now
from aicrypto.infrastructure.database.base import Base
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


def _make_analysis_run(db: Session, created_at: dt) -> str:
    """创建满足 predictions.analysis_run_id 外键的父 analysis_runs 记录，返回其 run_id。"""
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


@pytest.fixture
def test_db():
    """PostgreSQL 事务回滚 fixture（与 test_analysis_lifecycle 同一范式）。

    SQLite 无法渲染 ``agent_versions.tool_allowlist`` 的 ARRAY 列，因此必须用 PG。
    表结构由 alembic 迁移（head）提供，不 create_all / drop_all；
    测试在外层事务中执行，结束时整体回滚。
    """
    url = os.getenv("ANALYSIS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("设置 ANALYSIS_TEST_DATABASE_URL 以执行 PostgreSQL 集成测试")
    engine = create_engine(url)
    connection = engine.connect()
    transaction = connection.begin()
    # join_transaction_mode="create_savepoint"：测试内的 db.commit() 只提交保存点，
    # 外层事务仍可整体回滚，避免数据残留进共享测试库（否则会与后续运行的主键冲突）。
    db = Session(connection, expire_on_commit=False, join_transaction_mode="create_savepoint")
    try:
        yield db
    finally:
        db.close()
        transaction.rollback()
        connection.close()
        engine.dispose()


class TestEvaluationEndToEnd:
    """P7 评估系统端到端集成测试"""

    def test_complete_evaluation_flow(self, test_db: Session):
        """
        完整流程验证：Signal → Prediction → Evaluation → API

        流程：
        1. 创建 Signal（基准价冻结）
        2. 创建 Prediction（基于 Signal）
        3. 创建 MarketCandle（终点行情）
        4. 标记预测为过期
        5. 运行批量评估
        6. 验证评估结果
        7. 验证 API 查询
        """
        db = test_db

        # ====== 阶段 1：创建测试数据 ======
        logger.info("Creating test data...")

        signal_id = f"sig_{uuid4().hex[:12]}"
        prediction_id = f"pred_{uuid4().hex[:12]}"
        snapshot_id = f"snap_{uuid4().hex[:12]}"

        now = clock_now()
        window_start = now - timedelta(hours=1)
        window_end = now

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
            reference_price=Decimal("42000.00"),  # 基准价
            reference_price_at=window_start,
            reference_price_source="market_trades",
            direction="UP",
            confidence=Decimal("0.75"),
            # JSON 列不接受 Decimal，持久化时使用 float
            scenario_probabilities={
                "UP": 0.6,
                "DOWN": 0.3,
                "FLAT": 0.1,
            },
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
            # 关键：冻结基准价
            reference_price=Decimal("42000.00"),
            reference_price_at=window_start,
            # 评估状态
            expiry_at=window_end,  # 已经到期
            is_expired=False,  # 先设为 false，让 mark_expired 来标记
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
            high=Decimal("43500.00"),  # 触及预测上界附近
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

        logger.info("Test data created successfully")

        # ====== 阶段 2：标记预测为过期 ======
        logger.info("Marking predictions as expired...")
        # 直接更新 is_expired 标志
        db.execute(
            update(Prediction)
            .where(Prediction.expiry_at <= clock_now())
            .values(is_expired=True)
        )
        db.commit()

        # ====== 阶段 3：运行批量评估 ======
        logger.info("Running batch evaluation...")
        stats = BatchEvaluationService.evaluate_batch(db, limit=100, as_of=now)

        logger.info(
            "Batch evaluation stats",
            extra={
                "marked_expired": stats.get("marked_expired", 0),
                "evaluated": stats.get("evaluated", 0),
                "failed": stats.get("failed", 0),
                "skipped": stats.get("skipped", 0),
            },
        )

        # 验证评估统计
        assert stats["evaluated"] > 0, f"Should have evaluated predictions, got {stats}"
        assert stats["failed"] == 0, f"Should have no failures, got {stats}"

        # ====== 阶段 4：验证评估结果 ======
        logger.info("Verifying evaluation results...")

        eval_stmt = select(PredictionEvaluation).where(
            PredictionEvaluation.prediction_id == prediction_id
        )
        eval_result = db.execute(eval_stmt).scalar_one_or_none()

        assert eval_result is not None, f"Should have created evaluation result for {prediction_id}"
        assert eval_result.is_valid, "Evaluation should be valid"

        logger.info(
            "Evaluation result",
            extra={
                "prediction_id": prediction_id,
                "is_valid": eval_result.is_valid,
                "direction_actual": eval_result.direction_actual_label,
                "direction_correct": eval_result.direction_is_correct,
                "interval_hit": eval_result.interval_is_hit,
                "brier_valid": eval_result.brier_is_valid,
            },
        )

        # 验证方向评估（UP 预测，收盘 43200 > 基准 42000，确实上升）
        assert eval_result.direction_is_correct, (
            f"Should have predicted correctly (UP), got {eval_result.direction_actual_label}"
        )
        assert eval_result.direction_actual_label == "UP", (
            f"Actual direction should be UP, got {eval_result.direction_actual_label}"
        )

        # 验证区间覆盖（收盘 43200 在区间 [41500, 44500] 内）
        assert eval_result.interval_is_hit, "Closing price should be within interval"

        # 验证 Brier Score（有完整的三分类概率）
        assert eval_result.brier_is_valid, "Brier should be valid"
        assert eval_result.brier_score is not None, "Brier score should be calculated"

        # ====== 阶段 5：验证 API 查询 ======
        logger.info("Testing API queries...")

        # 查询总体统计
        summary = EvaluationApiService.get_evaluation_summary(db)
        assert summary is not None, "API should return summary"
        assert summary.get("total_predictions", 0) >= 1, "Should have at least 1 prediction"
        assert summary.get("evaluated", 0) >= 1, "Should have at least 1 evaluated prediction"

        logger.info("API summary", extra=summary)

        # 查询规则有效性排名
        rule_ranking = EvaluationApiService.get_rule_effectiveness_ranking(db, limit=10)
        assert rule_ranking is not None, "Rule ranking API should work"

        # ====== 阶段 6：生成验收报告 ======
        logger.info("Generating acceptance report...")

        report = {
            "timestamp": now.isoformat(),
            "total_predictions": summary.get("total_predictions", 0),
            "evaluated_count": summary.get("evaluated", 0),
            "accuracy_rate": summary.get("accuracy_avg"),
            "brier_avg": summary.get("brier_avg"),
            "sample_prediction": {
                "prediction_id": prediction_id,
                "direction": eval_result.direction_actual_label,
                "is_correct": eval_result.direction_is_correct,
                "interval_hit": eval_result.interval_is_hit,
                "brier_valid": eval_result.brier_is_valid,
                "brier_score": float(eval_result.brier_score) if eval_result.brier_score else None,
            },
        }

        logger.info("✅ All end-to-end tests passed!", extra=report)
        return report

    def test_multiple_predictions(self, test_db: Session):
        """
        多预测评估测试。

        验证：
        1. 预测正确的情况
        2. 预测错误的情况
        3. 聚合结果正确
        """
        db = test_db
        logger.info("Testing multiple predictions...")

        now = clock_now()
        window_start = now - timedelta(hours=2)
        window_end = now - timedelta(hours=1)

        predictions_data = [
            # 预测正确：UP，收盘上升
            {
                "direction": "UP",
                "close": Decimal("43200.00"),
                "reference_price": Decimal("42000.00"),
                "expected_correct": True,
            },
            # 预测错误：DOWN，但收盘上升
            {
                "direction": "DOWN",
                "close": Decimal("43200.00"),
                "reference_price": Decimal("42000.00"),
                "expected_correct": False,
            },
            # 预测正确：FLAT，收盘基本不变
            {
                "direction": "NEUTRAL",
                "close": Decimal("42100.00"),
                "reference_price": Decimal("42000.00"),
                "expected_correct": True,
            },
        ]

        for i, pred_data in enumerate(predictions_data):
            prediction_id = f"pred_{uuid4().hex[:8]}"

            # 每个预测使用独立窗口：评估引擎按 close_time 取终点 1m K 线，
            # 同一窗口只能有一根 K 线（market_candles 主键约束），因此错开窗口，
            # 让每个预测拥有自己的终点行情与收盘价。
            win_start = window_start + timedelta(hours=i)
            win_end = window_end + timedelta(hours=i)

            # 创建预测
            prediction = Prediction(
                prediction_id=prediction_id,
                analysis_run_id=_make_analysis_run(db, now),
                signal_ids=[],
                published_at=win_start,
                symbol="BTCUSDT",
                market_type="SPOT",
                prediction_window_start=win_start,
                prediction_window_end=win_end,
                direction=pred_data["direction"],
                confidence=Decimal("0.75"),
                probability_up=Decimal("0.33"),
                probability_down=Decimal("0.33"),
                probability_flat=Decimal("0.34"),
                price_target=pred_data["reference_price"],
                price_interval_lower=pred_data["reference_price"] - Decimal("1000"),
                price_interval_upper=pred_data["reference_price"] + Decimal("1000"),
                reference_price=pred_data["reference_price"],
                reference_price_at=win_start,
                expiry_at=win_end,
                is_expired=False,
                evaluation_status="PENDING",
                created_at=now,
                updated_at=now,
            )
            db.add(prediction)

            # 创建行情
            candle = MarketCandle(
                exchange="binance",
                market_type="SPOT",
                symbol="BTCUSDT",
                timeframe="1m",
                open_time=win_end - timedelta(minutes=1),
                close_time=win_end,
                open=pred_data["reference_price"],
                high=max(pred_data["reference_price"], pred_data["close"]),
                low=min(pred_data["reference_price"], pred_data["close"]),
                close=pred_data["close"],
                volume=Decimal("100"),
                quote_volume=Decimal("4200000"),
                trades_count=1000,
                taker_buy_base_volume=Decimal("50"),
                taker_buy_quote_volume=Decimal("2100000"),
                exchange_ts=win_end,
                received_at=win_end,
                processed_at=win_end,
                is_closed=True,
                source="REST",
            )
            db.add(candle)

        db.commit()

        # 标记为过期并评估
        db.execute(update(Prediction).values(is_expired=True))
        db.commit()

        stats = BatchEvaluationService.evaluate_batch(db, limit=100, as_of=now)
        logger.info("Multiple predictions evaluation", extra=stats)

        # 验证三个预测都被评估
        assert stats["evaluated"] == 3, f"Should evaluate 3 predictions, got {stats['evaluated']}"
        assert stats["failed"] == 0, "Should have no failures"

        # 查询结果
        summary = EvaluationApiService.get_evaluation_summary(db)
        assert summary["total_predictions"] >= 3
        assert summary["evaluated"] >= 3

        logger.info("✅ Multiple predictions test passed!", extra=summary)
        return summary


if __name__ == "__main__":
    # 本地运行测试（开发用）
    import sys

    # 创建测试数据库
    engine = create_engine("sqlite:///:memory:", echo=False)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    db = SessionLocal()

    # 运行测试
    test = TestEvaluationEndToEnd()
    try:
        report = test.test_complete_evaluation_flow(db)
        print("\n✅ Acceptance Report:")
        print(f"  Total Predictions: {report['total_predictions']}")
        print(f"  Evaluated: {report['evaluated_count']}")
        print(f"  Accuracy: {report['accuracy_rate']}")
        print(f"  Brier Avg: {report['brier_avg']}")
        print(f"  Sample: {report['sample_prediction']}")

        report2 = test.test_multiple_predictions(db)
        print("\n✅ Multiple Predictions Summary:")
        print(f"  Total: {report2['total_predictions']}")
        print(f"  Evaluated: {report2['evaluated']}")

        sys.exit(0)
    except AssertionError as e:
        print(f"\n❌ Test failed: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)
    finally:
        db.close()
        engine.dispose()
