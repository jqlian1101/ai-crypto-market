"""
评估与通知定时任务定义

用于与调度框架（如 APScheduler）集成。
这些函数在调度器上下文中运行，处理周期性的评估和通知。
"""

from datetime import datetime as dt, timedelta
import logging

from aicrypto.infrastructure.database.session import session_scope
from aicrypto.services.batch_evaluation import BatchEvaluationService
from aicrypto.services.notification_manager import NotificationManager
from aicrypto.infrastructure.logging import get_logger

logger = get_logger(__name__)


class ScheduledEvaluationTasks:
    """评估定时任务"""

    @staticmethod
    def run_batch_evaluation(limit: int = 100) -> dict:
        """
        运行一批评估

        应定时调用（如每 5 分钟）

        Args:
            limit: 单次评估的最大预测数

        Returns:
            统计字典
        """
        logger.info("Starting batch evaluation task", extra={"limit": limit})

        try:
            with session_scope() as db:
                result = BatchEvaluationService.evaluate_batch(db, limit=limit)
                return result

        except Exception as e:
            logger.error(
                f"Batch evaluation task failed: {str(e)}",
                exc_info=True,
            )
            return {"status": "FAILED", "error": str(e)}

    @staticmethod
    def run_aggregation_and_metrics(window_days: int = 7) -> dict:
        """
        运行指标聚合

        应在批量评估后调用（如每 1 小时）

        Args:
            window_days: 聚合时间窗口（天）

        Returns:
            统计字典
        """
        logger.info("Starting metrics aggregation task", extra={"window_days": window_days})

        try:
            with session_scope() as db:
                # TODO: 实现完整的指标聚合逻辑
                logger.warning("Metrics aggregation task not fully implemented")
                return {
                    "aggregated_groups": 0,
                    "status": "PENDING_IMPLEMENTATION",
                }

        except Exception as e:
            logger.error(
                f"Metrics aggregation task failed: {str(e)}",
                exc_info=True,
            )
            return {"status": "FAILED", "error": str(e)}


class ScheduledNotificationTasks:
    """通知定时任务"""

    @staticmethod
    def send_pending_notifications() -> dict:
        """
        发送待投递的通知

        应定时调用（如每 1 分钟）

        Returns:
            投递统计
        """
        logger.info("Starting notification send task")

        try:
            with session_scope() as db:
                # TODO: 实现完整的通知投递逻辑
                logger.warning("Notification send task not fully implemented")
                return {
                    "sent": 0,
                    "failed": 0,
                    "status": "PENDING_IMPLEMENTATION",
                }

        except Exception as e:
            logger.error(
                f"Notification send task failed: {str(e)}",
                exc_info=True,
            )
            return {"status": "FAILED", "error": str(e)}

    @staticmethod
    def clean_old_notifications(retention_days: int = 30) -> dict:
        """
        清理过期的通知记录

        应定期调用（如每天）

        Args:
            retention_days: 保留天数

        Returns:
            清理统计
        """
        logger.info("Starting notification cleanup task", extra={"retention_days": retention_days})

        try:
            # TODO: 实现清理逻辑
            logger.warning("Notification cleanup task not fully integrated")
            return {"deleted": 0, "status": "PENDING_INTEGRATION"}

        except Exception as e:
            logger.error(
                f"Notification cleanup task failed: {str(e)}",
                exc_info=True,
            )
            return {"status": "FAILED", "error": str(e)}


# ============================================================================
# 任务配置（供调度器使用）
# ============================================================================

SCHEDULED_TASKS = [
    {
        "name": "evaluation_batch",
        "func": "aicrypto.services.scheduled_tasks:ScheduledEvaluationTasks.run_batch_evaluation",
        "trigger": "interval",
        "minutes": 5,
        "max_instances": 1,
        "coalesce": True,  # 避免堆积任务
        "misfire_grace_time": 60,  # 错过的任务在 60 秒内仍会执行
        "kwargs": {"limit": 100},
    },
    {
        "name": "metrics_aggregation",
        "func": "aicrypto.services.scheduled_tasks:ScheduledEvaluationTasks.run_aggregation_and_metrics",
        "trigger": "interval",
        "hours": 1,
        "max_instances": 1,
        "coalesce": True,
        "kwargs": {"window_days": 7},
    },
    {
        "name": "notification_send",
        "func": "aicrypto.services.scheduled_tasks:ScheduledNotificationTasks.send_pending_notifications",
        "trigger": "interval",
        "seconds": 60,
        "max_instances": 1,
        "coalesce": True,
    },
    {
        "name": "notification_cleanup",
        "func": "aicrypto.services.scheduled_tasks:ScheduledNotificationTasks.clean_old_notifications",
        "trigger": "cron",
        "hour": "2",  # 凌晨 2 点
        "minute": "0",
        "max_instances": 1,
        "kwargs": {"retention_days": 30},
    },
]


def register_tasks_with_scheduler(scheduler):
    """
    将任务注册到调度器

    Usage:
        from apscheduler.schedulers.asyncio import AsyncIOScheduler
        from aicrypto.services.scheduled_tasks import register_tasks_with_scheduler

        scheduler = AsyncIOScheduler()
        register_tasks_with_scheduler(scheduler)
        scheduler.start()

    Args:
        scheduler: APScheduler 的 AsyncIOScheduler 实例
    """
    for task_config in SCHEDULED_TASKS:
        logger.info(f"Registering task: {task_config['name']}")
        try:
            scheduler.add_job(**task_config)
        except Exception as e:
            logger.error(
                f"Failed to register task {task_config['name']}: {str(e)}",
                exc_info=True,
            )
