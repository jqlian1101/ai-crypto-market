"""
预测登记与生命周期管理服务

职责：
1. 从分析报告登记新预测 → predictions 表
2. 追踪预测到期与评估状态
3. 批量标记过期预测
"""

from datetime import datetime as dt
from decimal import Decimal
from typing import Optional
from uuid import uuid4

from sqlalchemy import and_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from aicrypto.infrastructure.logging import get_logger
from aicrypto.infrastructure.database.models.evaluation import Prediction
from aicrypto.infrastructure.database.models.report import AnalysisRunRecord

logger = get_logger(__name__)


class PredictionManager:
    """预测登记与管理"""

    @staticmethod
    async def register_prediction(
        db: AsyncSession,
        analysis_run_id: str,
        symbol: str,
        market_type: str,
        direction: str,
        confidence: Optional[Decimal] = None,
        probability_up: Optional[Decimal] = None,
        probability_down: Optional[Decimal] = None,
        probability_flat: Optional[Decimal] = None,
        price_target: Optional[Decimal] = None,
        price_interval_lower: Optional[Decimal] = None,
        price_interval_upper: Optional[Decimal] = None,
        prediction_window_start: Optional[dt] = None,
        prediction_window_end: Optional[dt] = None,
        expiry_at: Optional[dt] = None,
        signal_ids: Optional[list[str]] = None,
    ) -> Prediction:
        """
        登记单条预测（通常从分析报告提取）

        PRD 30.9.2：
        - prediction_id 由系统生成（run_id + symbol）
        - 时间窗口冻结后不可变
        - 预测到期时刻必须明确指定（评估的 t1）

        Args:
            db: 数据库会话
            analysis_run_id: 分析运行ID
            symbol: 交易对
            market_type: 市场类型
            direction: 预测方向（UP/DOWN/NEUTRAL）
            confidence: 置信度（仅参考）
            probability_up/down/flat: 三分类概率（供 Brier Score）
            price_target: 点价预测
            price_interval_lower/upper: 区间预测
            prediction_window_start: 预测窗口开始
            prediction_window_end: 预测窗口结束
            expiry_at: 预测到期时刻
            signal_ids: 相关信号列表

        Returns:
            创建的 Prediction 对象
        """
        # 生成预测ID（run_id + symbol + uuid 后缀）
        prediction_id = f"{analysis_run_id}:{symbol}:{uuid4().hex[:8]}"

        # 获取分析运行以提取发布时刻
        result = await db.execute(
            select(AnalysisRunRecord).where(
                AnalysisRunRecord.run_id == analysis_run_id
            )
        )
        analysis_run = result.scalar_one_or_none()
        if not analysis_run:
            raise ValueError(f"Analysis run {analysis_run_id} not found")

        published_at = analysis_run.finished_at or dt.utcnow()

        # 创建预测记录
        prediction = Prediction(
            prediction_id=prediction_id,
            analysis_run_id=analysis_run_id,
            signal_ids=signal_ids or [],
            published_at=published_at,
            symbol=symbol,
            market_type=market_type,
            prediction_window_start=prediction_window_start or dt.utcnow(),
            prediction_window_end=prediction_window_end or dt.utcnow(),
            direction=direction,
            confidence=confidence,
            probability_up=probability_up,
            probability_down=probability_down,
            probability_flat=probability_flat,
            price_target=price_target,
            price_interval_lower=price_interval_lower,
            price_interval_upper=price_interval_upper,
            expiry_at=expiry_at or dt.utcnow(),
            is_expired=False,
            evaluation_status="PENDING",
        )

        db.add(prediction)
        await db.flush()

        logger.info(
            f"Registered prediction {prediction_id}",
            extra={
                "prediction_id": prediction_id,
                "symbol": symbol,
                "direction": direction,
                "expiry_at": expiry_at,
            },
        )

        return prediction

    @staticmethod
    async def mark_expired(
        db: AsyncSession,
        as_of: Optional[dt] = None,
    ) -> int:
        """
        标记所有已到期的预测（is_expired=true）

        批量更新，不触发评估逻辑（评估由独立任务处理）

        Args:
            db: 数据库会话
            as_of: 时间基准（默认 UTC now）

        Returns:
            标记为过期的预测数量
        """
        if as_of is None:
            as_of = dt.utcnow()

        # 更新所有 expiry_at <= now 且 is_expired=false 的预测
        stmt = (
            update(Prediction)
            .where(
                and_(
                    Prediction.expiry_at <= as_of,
                    Prediction.is_expired == False,  # noqa: E712
                )
            )
            .values(is_expired=True)
        )

        result = await db.execute(stmt)
        expired_count = result.rowcount

        if expired_count > 0:
            logger.info(f"Marked {expired_count} predictions as expired", extra={
                "expired_count": expired_count,
                "as_of": as_of,
            })

        return expired_count

    @staticmethod
    async def get_pending_evaluations(
        db: AsyncSession,
        limit: int = 100,
    ) -> list[Prediction]:
        """
        获取待评估的预测列表（已到期但未评估）

        用于批量评估任务

        Args:
            db: 数据库会话
            limit: 单次取出的最大数量

        Returns:
            预测列表
        """
        stmt = (
            select(Prediction)
            .where(
                and_(
                    Prediction.is_expired == True,  # noqa: E712
                    Prediction.evaluation_status == "PENDING",
                )
            )
            .order_by(Prediction.expiry_at)
            .limit(limit)
        )

        result = await db.execute(stmt)
        predictions = result.scalars().all()

        return list(predictions)

    @staticmethod
    async def update_evaluation_status(
        db: AsyncSession,
        prediction_id: str,
        new_status: str,
        skip_reason: Optional[str] = None,
    ) -> Prediction:
        """
        更新预测的评估状态

        PRD 30.9.2：evaluation_status 转换
        PENDING → EVALUATING → COMPLETED/FAILED/SKIPPED

        Args:
            db: 数据库会话
            prediction_id: 预测ID
            new_status: 新状态（PENDING/EVALUATING/COMPLETED/FAILED/SKIPPED）
            skip_reason: 若被跳过，记录原因

        Returns:
            更新后的 Prediction 对象
        """
        stmt = select(Prediction).where(Prediction.prediction_id == prediction_id)
        result = await db.execute(stmt)
        prediction = result.scalar_one_or_none()

        if not prediction:
            raise ValueError(f"Prediction {prediction_id} not found")

        prediction.evaluation_status = new_status
        if skip_reason:
            prediction.evaluation_skip_reason = skip_reason

        await db.flush()

        logger.debug(f"Updated prediction {prediction_id} status to {new_status}")

        return prediction
