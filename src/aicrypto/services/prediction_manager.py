"""
预测登记与生命周期管理服务

职责：
1. 从分析报告登记新预测 → predictions 表
2. 追踪预测到期与评估状态
3. 批量标记过期预测
"""

from datetime import datetime as dt
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import and_, select, update
from sqlalchemy.orm import Session

from aicrypto.common.clock import now as _now
from aicrypto.infrastructure.database.models.evaluation import Prediction
from aicrypto.infrastructure.database.models.report import AnalysisRunRecord
from aicrypto.infrastructure.logging import get_logger

logger = get_logger(__name__)


class PredictionManager:
    """预测登记与管理"""

    @staticmethod
    def register_prediction(
        db: Session,
        analysis_run_id: str,
        symbol: str,
        market_type: str,
        direction: str,
        confidence: Decimal | None = None,
        probability_up: Decimal | None = None,
        probability_down: Decimal | None = None,
        probability_flat: Decimal | None = None,
        price_target: Decimal | None = None,
        price_interval_lower: Decimal | None = None,
        price_interval_upper: Decimal | None = None,
        prediction_window_start: dt | None = None,
        prediction_window_end: dt | None = None,
        expiry_at: dt | None = None,
        signal_ids: list[str] | None = None,
        published_at: dt | None = None,
        reference_price: Decimal | None = None,
        reference_price_at: dt | None = None,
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
            published_at: 预测发布时刻（PRD 33.2 的 t0）。调用方已知真实发布
                时刻时必须显式传入：用 ``run.finished_at`` 或当前时刻代替会
                让基准价的 5 秒新鲜度判定发生偏移。
            reference_price: 已冻结的基准价 P0（PRD 33.2）
            reference_price_at: P0 的本地接收时刻 received_at（用于新鲜度追溯）

        Returns:
            创建的 Prediction 对象
        """
        # 生成预测ID（run_id + symbol + uuid 后缀）
        prediction_id = f"{analysis_run_id}:{symbol}:{uuid4().hex[:8]}"

        if published_at is not None:
            resolved_published_at = published_at
        else:
            # 兼容路径：调用方未提供发布时刻时退回运行记录的完成时刻。
            # 新调用方应显式传入 published_at，避免与真实发布时间偏移。
            result = db.execute(
                select(AnalysisRunRecord).where(AnalysisRunRecord.run_id == analysis_run_id)
            )
            analysis_run = result.scalar_one_or_none()
            if not analysis_run:
                raise ValueError(f"Analysis run {analysis_run_id} not found")
            resolved_published_at = analysis_run.finished_at or _now()

        # 创建预测记录
        prediction = Prediction(
            prediction_id=prediction_id,
            analysis_run_id=analysis_run_id,
            signal_ids=signal_ids or [],
            published_at=resolved_published_at,
            symbol=symbol,
            market_type=market_type,
            prediction_window_start=prediction_window_start or _now(),
            prediction_window_end=prediction_window_end or _now(),
            direction=direction,
            confidence=confidence,
            probability_up=probability_up,
            probability_down=probability_down,
            probability_flat=probability_flat,
            price_target=price_target,
            price_interval_lower=price_interval_lower,
            price_interval_upper=price_interval_upper,
            reference_price=reference_price,
            reference_price_at=reference_price_at,
            expiry_at=expiry_at or _now(),
            is_expired=False,
            evaluation_status="PENDING",
            # 模型上为 NOT NULL 且无默认值；此前从未有生产调用方，缺失未暴露。
            created_at=_now(),
            updated_at=_now(),
        )

        db.add(prediction)
        db.flush()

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
    def mark_expired(
        db: Session,
        as_of: dt | None = None,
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
            as_of = _now()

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
            .returning(Prediction.prediction_id)
        )

        expired_count = len(db.execute(stmt).scalars().all())

        if expired_count > 0:
            logger.info(
                f"Marked {expired_count} predictions as expired",
                extra={
                    "expired_count": expired_count,
                    "as_of": as_of,
                },
            )

        return expired_count

    @staticmethod
    def get_pending_evaluations(
        db: Session,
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

        result = db.execute(stmt)
        predictions = result.scalars().all()

        return list(predictions)

    @staticmethod
    def update_evaluation_status(
        db: Session,
        prediction_id: str,
        new_status: str,
        skip_reason: str | None = None,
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
        result = db.execute(stmt)
        prediction = result.scalar_one_or_none()

        if not prediction:
            raise ValueError(f"Prediction {prediction_id} not found")

        prediction.evaluation_status = new_status
        if skip_reason:
            prediction.evaluation_skip_reason = skip_reason

        db.flush()

        logger.debug(f"Updated prediction {prediction_id} status to {new_status}")

        return prediction
