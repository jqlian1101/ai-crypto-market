"""
端到端集成测试：Signal → Prediction → Evaluation → Metrics

验证完整的评估流程
"""

from datetime import datetime as dt
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from aicrypto.infrastructure.database.base import Base
from aicrypto.infrastructure.database.models.evaluation import (
    Prediction,
    PredictionEvaluation,
    Signal,
)
from aicrypto.infrastructure.database.models.market import MarketCandle
from aicrypto.infrastructure.logging import get_logger
from aicrypto.services.batch_evaluation import BatchEvaluationService
from aicrypto.services.evaluation_api import EvaluationApiService

logger = get_logger(__name__)


class TestEvaluationEndToEnd:
    """端到端集成测试"""

    @pytest.mark.asyncio
    async def test_complete_evaluation_flow(self):
        """
        完整流程验证

        1. 创建 Signal（基准价冻结）
        2. 创建 Prediction（基于 Signal）
        3. 创建 MarketCandle（终点行情）
        4. 运行批量评估
        5. 验证评估结果
        6. 验证 API 查询
        """
        # 使用内存数据库进行测试
        engine = create_async_engine(
            "sqlite+aiosqlite:///:memory:",
            echo=False,
        )

        # 创建所有表
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        async_session = sessionmaker(
            engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

        async with async_session() as db:
            # ====== 阶段 1：创建测试数据 ======
            signal_id = f"sig_{uuid4().hex[:12]}"
            prediction_id = f"pred_{uuid4().hex[:12]}"
            snapshot_id = f"snap_{uuid4().hex[:12]}"

            now = dt.utcnow()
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
                scenario_probabilities={
                    "UP": Decimal("0.6"),
                    "DOWN": Decimal("0.3"),
                    "FLAT": Decimal("0.1"),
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
                analysis_run_id=f"run_{uuid4().hex[:12]}",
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
                expiry_at=window_end + timedelta(hours=1),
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

            await db.commit()

            # ====== 阶段 2：运行批量评估 ======
            logger.info("Starting batch evaluation...")
            stats = await BatchEvaluationService.evaluate_batch(db, limit=100, as_of=now)

            # 验证评估统计
            assert stats["evaluated"] > 0, "Should have evaluated predictions"
            assert stats["failed"] == 0, "Should have no failures"

            # ====== 阶段 3：验证评估结果 ======
            from sqlalchemy import select

            eval_result_stmt = select(PredictionEvaluation).where(
                PredictionEvaluation.prediction_id == prediction_id
            )
            result = await db.execute(eval_result_stmt)
            eval_result = result.scalar_one_or_none()

            assert eval_result is not None, "Should have created evaluation result"
            assert eval_result.is_valid, "Evaluation should be valid"

            # 验证方向评估（UP 预测，收盘 43200 > 基准 42000，确实上升）
            assert eval_result.direction_is_correct, "Should have predicted correctly (UP)"
            assert eval_result.direction_actual_label == "UP", "Actual direction should be UP"

            # 验证区间覆盖（收盘 43200 在区间 [41500, 44500] 内）
            assert eval_result.interval_is_hit, "Closing price should be within interval"

            # 验证 Brier Score（有完整的三分类概率）
            assert eval_result.brier_is_valid, "Brier should be valid"
            assert eval_result.brier_score is not None, "Brier score should be calculated"

            # ====== 阶段 4：验证 API 查询 ======
            logger.info("Testing API queries...")

            # 查询总体统计
            summary = await EvaluationApiService.get_evaluation_summary(db)
            assert summary["total_predictions"] >= 1, "Should have at least 1 prediction"
            assert summary["evaluated"] >= 1, "Should have at least 1 evaluated prediction"

            # 查询规则有效性排名
            rule_ranking = await EvaluationApiService.get_rule_effectiveness_ranking(db, limit=10)
            # 注意：anomaly_evaluations 表是分开的，这个测试不会返回结果
            # 但 API 应该正确处理

            logger.info("All end-to-end tests passed!")

            # ====== 阶段 5：生成验收报告 ======
            report = {
                "timestamp": now.isoformat(),
                "total_predictions": summary["total_predictions"],
                "evaluated_count": summary["evaluated"],
                "accuracy_rate": summary["accuracy_avg"],
                "brier_avg": summary["brier_avg"],
                "sample_prediction": {
                    "prediction_id": prediction_id,
                    "direction": eval_result.direction_actual_label,
                    "is_correct": eval_result.direction_is_correct,
                    "interval_hit": eval_result.interval_is_hit,
                    "brier_valid": eval_result.brier_is_valid,
                },
            }

            logger.info("Acceptance report", extra=report)

            return report

    @pytest.mark.asyncio
    async def test_evaluation_with_multiple_scenarios(self):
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
        pass


if __name__ == "__main__":
    import asyncio

    async def run_tests():
        test = TestEvaluationEndToEnd()
        report = await test.test_complete_evaluation_flow()
        print("\\nAcceptance Report:")
        print(f"  Total Predictions: {report['total_predictions']}")
        print(f"  Evaluated: {report['evaluated_count']}")
        print(f"  Accuracy: {report['accuracy_rate']}")
        print(f"  Brier Avg: {report['brier_avg']}")
        print(f"  Sample: {report['sample_prediction']}")

    asyncio.run(run_tests())
