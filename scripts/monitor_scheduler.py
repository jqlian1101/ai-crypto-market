"""
调度器监控脚本

监控评估系统运行状态、任务执行情况、关键指标
用于 48h 验收期间的监控
"""

import asyncio
from datetime import datetime as dt, timedelta
from typing import Dict, Any, List

from sqlalchemy import and_, select, func
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker

from aicrypto.infrastructure.database.base import Base
from aicrypto.infrastructure.database.models.evaluation import (
    Prediction,
    PredictionEvaluation,
)
from aicrypto.infrastructure.logging import get_logger

logger = get_logger(__name__)


class SchedulerMonitor:
    """调度器监控"""

    def __init__(self, database_url: str):
        self.database_url = database_url
        self.engine = None
        self.session_maker = None

    async def initialize(self):
        """初始化数据库连接"""
        self.engine = create_async_engine(self.database_url, echo=False)
        self.session_maker = sessionmaker(
            self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

    async def get_metrics(self) -> Dict[str, Any]:
        """
        获取关键指标

        Returns:
            {
                "timestamp": ISO datetime,
                "predictions": {
                    "total": int,
                    "pending": int,
                    "evaluating": int,
                    "completed": int,
                    "failed": int,
                    "skipped": int,
                },
                "evaluations": {
                    "total": int,
                    "valid": int,
                    "accuracy_pct": float,
                    "brier_avg": float,
                },
                "performance": {
                    "avg_latency_ms": float,
                    "success_rate_pct": float,
                },
            }
        """
        async with self.session_maker() as db:
            timestamp = dt.utcnow()

            # 预测统计
            total_pred_stmt = select(func.count(Prediction.prediction_id))
            result = await db.execute(total_pred_stmt)
            total_predictions = result.scalar() or 0

            # 按状态统计
            status_stmt = (
                select(
                    Prediction.evaluation_status,
                    func.count(Prediction.prediction_id).label("count"),
                )
                .group_by(Prediction.evaluation_status)
            )
            result = await db.execute(status_stmt)
            status_counts = {row[0]: row[1] for row in result.all()}

            # 评估统计
            total_evals_stmt = select(func.count(PredictionEvaluation.evaluation_id))
            result = await db.execute(total_evals_stmt)
            total_evaluations = result.scalar() or 0

            # 有效评估
            valid_evals_stmt = select(
                func.count(PredictionEvaluation.evaluation_id)
            ).where(PredictionEvaluation.is_valid == True)
            result = await db.execute(valid_evals_stmt)
            valid_evaluations = result.scalar() or 0

            # 准确率
            accuracy_stmt = (
                select(func.avg(PredictionEvaluation.direction_is_correct.cast(float)))
                .where(PredictionEvaluation.is_valid == True)
            )
            result = await db.execute(accuracy_stmt)
            accuracy_pct = ((result.scalar() or 0) * 100)

            # Brier 平均值
            brier_stmt = (
                select(func.avg(PredictionEvaluation.brier_score))
                .where(PredictionEvaluation.brier_is_valid == True)
            )
            result = await db.execute(brier_stmt)
            brier_avg = result.scalar()

            # 成功率（已完成 / 总数）
            success_rate = (
                (status_counts.get("COMPLETED", 0) / total_predictions * 100)
                if total_predictions > 0
                else 0
            )

            return {
                "timestamp": timestamp.isoformat(),
                "predictions": {
                    "total": total_predictions,
                    "pending": status_counts.get("PENDING", 0),
                    "evaluating": status_counts.get("EVALUATING", 0),
                    "completed": status_counts.get("COMPLETED", 0),
                    "failed": status_counts.get("FAILED", 0),
                    "skipped": status_counts.get("SKIPPED", 0),
                },
                "evaluations": {
                    "total": total_evaluations,
                    "valid": valid_evaluations,
                    "accuracy_pct": float(accuracy_pct) if accuracy_pct else None,
                    "brier_avg": float(brier_avg) if brier_avg else None,
                },
                "performance": {
                    "success_rate_pct": float(success_rate),
                },
            }

    async def monitor_loop(self, interval_seconds: int = 60, duration_hours: int = 48):
        """
        持续监控

        Args:
            interval_seconds: 检查间隔（秒）
            duration_hours: 监控总时长（小时）
        """
        await self.initialize()

        logger.info(
            "Starting scheduler monitor",
            extra={
                "interval_seconds": interval_seconds,
                "duration_hours": duration_hours,
            },
        )

        start_time = dt.utcnow()
        end_time = start_time + timedelta(hours=duration_hours)

        metrics_history: List[Dict[str, Any]] = []

        try:
            while dt.utcnow() < end_time:
                try:
                    metrics = await self.get_metrics()
                    metrics_history.append(metrics)

                    logger.info(
                        "Scheduler metrics",
                        extra={
                            "predictions_total": metrics["predictions"]["total"],
                            "predictions_completed": metrics["predictions"]["completed"],
                            "evaluations_total": metrics["evaluations"]["total"],
                            "accuracy_pct": metrics["evaluations"]["accuracy_pct"],
                            "success_rate_pct": metrics["performance"]["success_rate_pct"],
                        },
                    )

                    # 检查告警条件
                    if metrics["performance"]["success_rate_pct"] < 90:
                        logger.warning(
                            "Low success rate detected",
                            extra={
                                "success_rate_pct": metrics["performance"]["success_rate_pct"],
                            },
                        )

                except Exception as e:
                    logger.error(f"Error collecting metrics: {str(e)}", exc_info=True)

                # 等待下一个检查周期
                await asyncio.sleep(interval_seconds)

            # 监控完成，生成报告
            logger.info("Monitor period complete")
            return self._generate_report(metrics_history)

        finally:
            if self.engine:
                await self.engine.dispose()

    def _generate_report(self, metrics_history: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        生成监控报告

        Args:
            metrics_history: 指标历史列表

        Returns:
            监控报告
        """
        if not metrics_history:
            return {"status": "NO_DATA"}

        # 计算统计
        total_checks = len(metrics_history)
        final_metrics = metrics_history[-1]

        # 计算平均成功率
        success_rates = [m["performance"]["success_rate_pct"] for m in metrics_history]
        avg_success_rate = sum(success_rates) / len(success_rates) if success_rates else 0

        # 计算准确率趋势
        accuracy_values = [
            m["evaluations"]["accuracy_pct"]
            for m in metrics_history
            if m["evaluations"]["accuracy_pct"] is not None
        ]

        report = {
            "monitor_start": metrics_history[0]["timestamp"],
            "monitor_end": final_metrics["timestamp"],
            "total_checks": total_checks,
            "final_state": {
                "predictions_total": final_metrics["predictions"]["total"],
                "predictions_completed": final_metrics["predictions"]["completed"],
                "evaluations_total": final_metrics["evaluations"]["total"],
                "accuracy_pct": final_metrics["evaluations"]["accuracy_pct"],
            },
            "statistics": {
                "avg_success_rate_pct": avg_success_rate,
                "min_success_rate_pct": min(success_rates) if success_rates else None,
                "max_success_rate_pct": max(success_rates) if success_rates else None,
                "avg_accuracy_pct": (
                    sum(accuracy_values) / len(accuracy_values) if accuracy_values else None
                ),
            },
            "status": (
                "PASS" if avg_success_rate >= 99 else "WARNING" if avg_success_rate >= 95 else "FAIL"
            ),
        }

        logger.info("Monitor report generated", extra=report)
        return report


async def main(database_url: str, interval_seconds: int = 60, duration_hours: int = 48):
    """
    主函数

    Args:
        database_url: 数据库 URL
        interval_seconds: 检查间隔
        duration_hours: 监控时长
    """
    monitor = SchedulerMonitor(database_url)
    report = await monitor.monitor_loop(interval_seconds, duration_hours)
    return report


if __name__ == "__main__":
    import sys
    import os

    database_url = os.getenv("DATABASE_URL", "")
    if not database_url:
        print("Error: DATABASE_URL environment variable not set")
        sys.exit(1)

    try:
        report = asyncio.run(main(database_url))
        print(f"\nMonitor Report:\n{report}")
    except Exception as e:
        logger.error(f"Fatal error: {str(e)}", exc_info=True)
        sys.exit(1)
