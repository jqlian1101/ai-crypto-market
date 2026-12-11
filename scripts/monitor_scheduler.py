"""
调度器监控脚本

监控评估系统运行状态、任务执行情况、关键指标
用于 48h 验收期间的监控

使用同步 SQLAlchemy 会话（``session_scope``），与后端栈一致；
监控结束后显式释放连接池。
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import timedelta
from typing import Any

from sqlalchemy import Float, func, select

from aicrypto.common.clock import now
from aicrypto.config.settings import Settings, get_settings
from aicrypto.infrastructure.database.models.evaluation import (
    Prediction,
    PredictionEvaluation,
)
from aicrypto.infrastructure.database.session import get_engine, session_scope
from aicrypto.infrastructure.logging import get_logger

logger = get_logger(__name__)


class SchedulerMonitor:
    """调度器监控"""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def get_metrics(self) -> dict[str, Any]:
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
                    "success_rate_pct": float,
                },
            }
        """
        with session_scope(self.settings) as db:
            timestamp = now()

            # 预测统计
            total_predictions = db.scalar(select(func.count(Prediction.prediction_id))) or 0

            # 按状态统计
            status_counts = {
                row[0]: row[1]
                for row in db.execute(
                    select(
                        Prediction.evaluation_status,
                        func.count(Prediction.prediction_id).label("count"),
                    ).group_by(Prediction.evaluation_status)
                ).all()
            }

            # 评估统计
            total_evaluations = (
                db.scalar(select(func.count(PredictionEvaluation.evaluation_id))) or 0
            )

            # 有效评估
            valid_evaluations = (
                db.scalar(
                    select(func.count(PredictionEvaluation.evaluation_id)).where(
                        PredictionEvaluation.is_valid.is_(True)
                    )
                )
                or 0
            )

            # 准确率
            accuracy_avg = db.scalar(
                select(func.avg(PredictionEvaluation.direction_is_correct.cast(Float))).where(
                    PredictionEvaluation.is_valid.is_(True)
                )
            )
            accuracy_pct = (accuracy_avg or 0) * 100

            # Brier 平均值
            brier_avg = db.scalar(
                select(func.avg(PredictionEvaluation.brier_score)).where(
                    PredictionEvaluation.brier_is_valid.is_(True)
                )
            )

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
                    "accuracy_pct": float(accuracy_pct) if accuracy_avg is not None else None,
                    "brier_avg": float(brier_avg) if brier_avg is not None else None,
                },
                "performance": {
                    "success_rate_pct": float(success_rate),
                },
            }

    def monitor_loop(self, interval_seconds: int = 60, duration_hours: int = 48) -> dict[str, Any]:
        """
        持续监控

        Args:
            interval_seconds: 检查间隔（秒）
            duration_hours: 监控总时长（小时）
        """
        if interval_seconds <= 0 or duration_hours <= 0:
            raise ValueError("interval_seconds and duration_hours must be positive")

        logger.info(
            "Starting scheduler monitor",
            interval_seconds=interval_seconds,
            duration_hours=duration_hours,
        )

        end_time = now() + timedelta(hours=duration_hours)
        metrics_history: list[dict[str, Any]] = []

        try:
            while now() < end_time:
                try:
                    metrics = self.get_metrics()
                    metrics_history.append(metrics)

                    logger.info(
                        "Scheduler metrics",
                        predictions_total=metrics["predictions"]["total"],
                        predictions_completed=metrics["predictions"]["completed"],
                        evaluations_total=metrics["evaluations"]["total"],
                        accuracy_pct=metrics["evaluations"]["accuracy_pct"],
                        success_rate_pct=metrics["performance"]["success_rate_pct"],
                    )

                    # 检查告警条件
                    if metrics["performance"]["success_rate_pct"] < 90:
                        logger.warning(
                            "Low success rate detected",
                            success_rate_pct=metrics["performance"]["success_rate_pct"],
                        )

                except Exception as e:
                    logger.error(f"Error collecting metrics: {e!s}", exc_info=True)

                # 等待下一个检查周期
                time.sleep(interval_seconds)

            # 监控完成，生成报告
            logger.info("Monitor period complete")
            return self._generate_report(metrics_history)

        finally:
            # 释放连接池，确保进程结束时不留悬挂连接
            get_engine().dispose()

    def _generate_report(self, metrics_history: list[dict[str, Any]]) -> dict[str, Any]:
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
                "PASS"
                if avg_success_rate >= 99
                else "WARNING"
                if avg_success_rate >= 95
                else "FAIL"
            ),
        }

        logger.info("Monitor report generated", extra=report)
        return report


def main(database_url: str, interval_seconds: int = 60, duration_hours: int = 48) -> dict[str, Any]:
    """
    主函数

    Args:
        database_url: 数据库 URL（由调用方从环境变量读取）
        interval_seconds: 检查间隔
        duration_hours: 监控时长
    """
    monitor = SchedulerMonitor()
    return monitor.monitor_loop(interval_seconds, duration_hours)


if __name__ == "__main__":
    import os

    database_url = os.getenv("DATABASE_URL", "")
    if not database_url:
        print("Error: DATABASE_URL environment variable not set")
        sys.exit(1)

    try:
        report = main(database_url)
        print(f"\nMonitor Report:\n{report}")
    except Exception as e:
        logger.error(f"Fatal error: {e!s}", exc_info=True)
        sys.exit(1)
