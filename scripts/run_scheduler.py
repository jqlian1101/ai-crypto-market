"""
调度器启动脚本

启动 APScheduler，注册所有定时任务（评估、聚合、通知等）
"""

import asyncio
import signal
import logging
import logging.config
from datetime import datetime as dt

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from aicrypto.infrastructure.logging import get_logger
from aicrypto.services.scheduled_tasks import SCHEDULED_TASKS, register_tasks_with_scheduler

logger = get_logger(__name__)


class SchedulerManager:
    """调度器管理器"""

    def __init__(self):
        self.scheduler = AsyncIOScheduler()
        self.running = False

    async def start(self):
        """启动调度器"""
        logger.info("Starting scheduler...")

        try:
            # 注册所有任务
            register_tasks_with_scheduler(self.scheduler)

            # 启动调度器
            self.scheduler.start()
            self.running = True

            logger.info(
                "Scheduler started successfully",
                extra={
                    "job_count": len(self.scheduler.get_jobs()),
                    "timestamp": dt.utcnow().isoformat(),
                },
            )

            # 列出所有任务
            for job in self.scheduler.get_jobs():
                logger.info(
                    f"Registered job: {job.name}",
                    extra={
                        "job_id": job.id,
                        "trigger": str(job.trigger),
                        "next_run_time": job.next_run_time.isoformat() if job.next_run_time else None,
                    },
                )

        except Exception as e:
            logger.error(f"Failed to start scheduler: {str(e)}", exc_info=True)
            raise

    async def stop(self):
        """停止调度器"""
        if self.running:
            logger.info("Stopping scheduler...")
            self.scheduler.shutdown()
            self.running = False
            logger.info("Scheduler stopped")

    async def run_forever(self):
        """运行调度器直到收到停止信号"""
        try:
            await self.start()
            # 保持运行
            while self.running:
                await asyncio.sleep(1)
        except KeyboardInterrupt:
            logger.info("Received interrupt signal")
            await self.stop()
        except Exception as e:
            logger.error(f"Scheduler error: {str(e)}", exc_info=True)
            await self.stop()
            raise


async def main():
    """主函数"""
    logger.info("AICryptoMarket Scheduler starting...")

    manager = SchedulerManager()

    # 处理信号
    def signal_handler(signum, frame):
        logger.info(f"Received signal {signum}")
        # 触发 KeyboardInterrupt
        raise KeyboardInterrupt()

    signal.signal(signal.SIGTERM, signal_handler)
    signal.signal(signal.SIGINT, signal_handler)

    try:
        await manager.run_forever()
    finally:
        await manager.stop()


if __name__ == "__main__":
    import sys

    # 启动调度器
    logger.info("=" * 60)
    logger.info("AICryptoMarket Scheduler Startup")
    logger.info("=" * 60)

    try:
        asyncio.run(main())
    except Exception as e:
        logger.error(f"Fatal error: {str(e)}", exc_info=True)
        sys.exit(1)
