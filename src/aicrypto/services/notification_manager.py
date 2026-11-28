"""
通知管理与告警系统

职责：
1. 评估失效时触发告警（SKIPPED_* 原因）
2. 准确率下降时预警
3. 告警去重（同窗口内不重复投递）
4. 多渠道路由（Feishu / Email / WebSocket）
"""

from dataclasses import dataclass
from datetime import datetime as dt, timedelta
from decimal import Decimal
from typing import Optional
from uuid import uuid4

from sqlalchemy import and_, select, insert
from sqlalchemy.ext.asyncio import AsyncSession

from aicrypto.domain.evaluation.evaluation_spec import (
    EvaluationSkipReason,
    SampleSizeStatus,
)
from aicrypto.infrastructure.database.models.evaluation import Prediction
from aicrypto.infrastructure.database.models.notification import NotificationEvent
from aicrypto.infrastructure.logging import get_logger

logger = get_logger(__name__)


# ============================================================================
# 告警触发条件
# ============================================================================

@dataclass
class AlertTrigger:
    """告警触发条件"""

    trigger_type: str
    """ 告警类型：EVALUATION_FAILED / ACCURACY_DROP / SAMPLE_INSUFFICIENT """

    severity: str
    """ 严重程度：INFO / WARN / CRITICAL """

    description: str
    """ 人类可读的描述 """

    metadata: dict
    """ 追踪元数据 """


# ============================================================================
# 告警管理器
# ============================================================================


class NotificationManager:
    """通知与告警管理"""

    # 去重窗口（秒）
    DEDUP_WINDOW_SECONDS = 3600  # 1 小时

    # 告警阈值
    ACCURACY_DROP_THRESHOLD_PCT = Decimal("5.00")  # 准确率下降 5% 以上
    MIN_SAMPLE_FOR_ALERT = 50  # 最少样本数，才触发下降告警

    @staticmethod
    async def check_evaluation_failure(
        db: AsyncSession,
        prediction: Prediction,
        skip_reason: Optional[str] = None,
    ) -> Optional[AlertTrigger]:
        """
        检查评估失效是否需要告警

        PRD 36.2：
        - SKIPPED_NO_BASE：基准价缺失 → WARN
        - SKIPPED_NO_ACTUAL_PRICE：终点价缺失 → WARN
        - SKIPPED_INSUFFICIENT_DATA：数据不足 → INFO

        Args:
            db: 数据库会话
            prediction: 预测对象
            skip_reason: 跳过原因

        Returns:
            AlertTrigger 或 None
        """
        if not skip_reason:
            return None

        # 判定严重程度
        if skip_reason in (
            EvaluationSkipReason.NO_REFERENCE_PRICE,
            EvaluationSkipReason.NO_ACTUAL_PRICE,
        ):
            severity = "WARN"
            description = f"预测 {prediction.prediction_id} 评估失败：{skip_reason}"
        elif skip_reason == EvaluationSkipReason.INSUFFICIENT_DATA:
            severity = "INFO"
            description = f"预测 {prediction.prediction_id} 数据不足，已跳过"
        else:
            severity = "INFO"
            description = f"预测 {prediction.prediction_id} 未知原因已跳过"

        return AlertTrigger(
            trigger_type="EVALUATION_FAILED",
            severity=severity,
            description=description,
            metadata={
                "prediction_id": prediction.prediction_id,
                "skip_reason": skip_reason,
                "symbol": prediction.symbol,
            },
        )

    @staticmethod
    async def check_accuracy_drop(
        db: AsyncSession,
        agent_id: str,
        model_name: str,
        new_accuracy_pct: Decimal,
        previous_accuracy_pct: Optional[Decimal] = None,
        sample_count: int = 0,
    ) -> Optional[AlertTrigger]:
        """
        检查准确率下降是否需要告警

        PRD 36.3：
        - 准确率下降 > ACCURACY_DROP_THRESHOLD_PCT → WARN
        - 样本数 < MIN_SAMPLE_FOR_ALERT 时不告警（统计噪声）

        Args:
            db: 数据库会话
            agent_id: Agent ID
            model_name: 模型名
            new_accuracy_pct: 新的准确率（%）
            previous_accuracy_pct: 前一时期的准确率（可选，用于对比）
            sample_count: 样本数

        Returns:
            AlertTrigger 或 None
        """
        # 样本数不足，不告警
        if sample_count < NotificationManager.MIN_SAMPLE_FOR_ALERT:
            return None

        # 如果有前期数据，对比下降幅度
        if previous_accuracy_pct is not None:
            drop = previous_accuracy_pct - new_accuracy_pct
            if drop > NotificationManager.ACCURACY_DROP_THRESHOLD_PCT:
                return AlertTrigger(
                    trigger_type="ACCURACY_DROP",
                    severity="WARN",
                    description=f"Agent {agent_id} 模型 {model_name} 准确率下降 {float(drop):.2f}%（{float(previous_accuracy_pct):.1f}% → {float(new_accuracy_pct):.1f}%）",
                    metadata={
                        "agent_id": agent_id,
                        "model_name": model_name,
                        "new_accuracy_pct": float(new_accuracy_pct),
                        "previous_accuracy_pct": float(previous_accuracy_pct),
                        "drop_pct": float(drop),
                        "sample_count": sample_count,
                    },
                )

        return None

    @staticmethod
    async def check_sample_size_insufficient(
        db: AsyncSession,
        agent_id: str,
        metric_type: str,
        sample_size: int,
        status: SampleSizeStatus,
    ) -> Optional[AlertTrigger]:
        """
        检查样本量不足是否需要告警

        PRD 36.4：
        - LOW_CONFIDENCE 时发出 INFO 级通知
        - INSUFFICIENT 时发出 WARN 级通知

        Args:
            db: 数据库会话
            agent_id: Agent ID
            metric_type: 指标类型（direction / brier / interval / path）
            sample_size: 当前样本数
            status: 样本量状态

        Returns:
            AlertTrigger 或 None
        """
        if status == SampleSizeStatus.INSUFFICIENT:
            severity = "WARN"
            description = f"Agent {agent_id} 的 {metric_type} 指标样本不足（仅 {sample_size} 条），排名资格暂时取消"
        elif status == SampleSizeStatus.LOW_CONFIDENCE:
            severity = "INFO"
            description = f"Agent {agent_id} 的 {metric_type} 指标样本 {sample_size} 条，置信度偏低"
        else:
            return None

        return AlertTrigger(
            trigger_type="SAMPLE_INSUFFICIENT",
            severity=severity,
            description=description,
            metadata={
                "agent_id": agent_id,
                "metric_type": metric_type,
                "sample_size": sample_size,
                "status": status.value,
            },
        )

    @staticmethod
    async def should_deduplicate(
        db: AsyncSession,
        fingerprint: str,
        window_seconds: int = DEDUP_WINDOW_SECONDS,
    ) -> bool:
        """
        检查是否应该去重（避免重复告警）

        PRD 36.5：
        同一 fingerprint 的告警，在去重窗口内只投递一次。

        Args:
            db: 数据库会话
            fingerprint: 告警指纹（内容哈希）
            window_seconds: 去重窗口（默认 1 小时）

        Returns:
            True 表示应该跳过（已在去重窗口内成功投递过）
        """
        # 查询去重窗口内是否有成功的投递
        window_start = dt.utcnow() - timedelta(seconds=window_seconds)

        stmt = (
            select(NotificationEvent)
            .where(
                and_(
                    NotificationEvent.fingerprint == fingerprint,
                    NotificationEvent.created_at >= window_start,
                    NotificationEvent.delivery_status == "SUCCESS",
                )
            )
            .limit(1)
        )

        result = await db.execute(stmt)
        existing = result.scalar_one_or_none()

        return existing is not None

    @staticmethod
    async def create_notification(
        db: AsyncSession,
        trigger: AlertTrigger,
        channel: str = "feishu",
        fingerprint: Optional[str] = None,
    ) -> NotificationEvent:
        """
        根据触发条件创建通知事件

        Args:
            db: 数据库会话
            trigger: 告警触发条件
            channel: 通知渠道（feishu / wecom_app / wecom_bot）
            fingerprint: 告警指纹（用于去重，默认从描述生成）

        Returns:
            创建的 NotificationEvent 对象
        """
        import hashlib

        if not fingerprint:
            # 从描述生成指纹
            fingerprint_str = f"{trigger.trigger_type}:{trigger.metadata.get('agent_id', 'global')}"
            fingerprint = hashlib.md5(fingerprint_str.encode()).hexdigest()

        # 检查是否需要去重
        should_skip = await NotificationManager.should_deduplicate(db, fingerprint)
        if should_skip:
            logger.info(
                f"Notification {fingerprint} deduplicated (within window)",
                extra={"fingerprint": fingerprint},
            )
            # 仍创建记录但标记为 SKIPPED
            delivery_status = "SKIPPED"
        else:
            delivery_status = "PENDING"

        # 创建通知事件
        event = NotificationEvent(
            notification_event_id=f"notif_{uuid4().hex[:16]}",
            created_at=dt.utcnow(),
            event_type=trigger.trigger_type,
            severity=trigger.severity,
            push_mode="async",  # 异步推送，不阻塞业务流程
            fingerprint=fingerprint,
            revision=0,
            channel=channel,
            rendered_type="markdown",  # 默认 markdown 格式
            recipient_summary="全体",  # 后续可支持分组
            payload_digest=hashlib.md5(trigger.description.encode()).hexdigest(),
            payload_bytes=len(trigger.description.encode()),
            delivery_status=delivery_status,
        )

        db.add(event)
        await db.flush()

        logger.info(
            f"Created notification {event.notification_event_id}",
            extra={
                "notification_event_id": event.notification_event_id,
                "trigger_type": trigger.trigger_type,
                "severity": trigger.severity,
                "delivery_status": delivery_status,
            },
        )

        return event

    @staticmethod
    async def send_to_feishu(
        db: AsyncSession,
        event: NotificationEvent,
        webhook_url: Optional[str] = None,
    ) -> bool:
        """
        发送通知到飞书

        PRD 36.6：
        - 使用 webhook 异步投递
        - 记录投递结果

        Args:
            db: 数据库会话
            event: 通知事件
            webhook_url: Feishu webhook URL

        Returns:
            是否成功投递
        """
        # TODO: 实现 Feishu webhook 调用
        # 现在仅记录日志
        logger.info(
            f"Would send notification to Feishu: {event.notification_event_id}",
            extra={
                "event_id": event.notification_event_id,
                "severity": event.severity,
                "trigger_type": event.event_type,
            },
        )

        # 标记为待发送
        event.delivery_status = "PENDING"
        return True
