"""
评估数据 API 服务

提供前端需要的数据查询接口：
- 预测准确率排行
- Brier Score 时间序列
- 规则有效性排名
- 资产表现热力图
"""

from datetime import datetime as dt
from datetime import timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from aicrypto.common.clock import now as clock_now
from aicrypto.common.errors import AICryptoError, ErrorCode
from aicrypto.infrastructure.database.models.evaluation import (
    AnomalyEvaluation,
    Prediction,
    PredictionEvaluation,
)
from aicrypto.infrastructure.logging import get_logger

logger = get_logger(__name__)


# ============================================================================
# 数据 DTO
# ============================================================================


class PredictionAccuracyRankItem:
    """预测准确率排行项"""

    def __init__(
        self,
        rank: int,
        agent_id: str,
        model_name: str,
        accuracy_pct: Decimal,
        sample_size: int,
        status: str,  # SUFFICIENT / LOW_CONFIDENCE / INSUFFICIENT
        can_rank: bool,
    ):
        self.rank = rank
        self.agent_id = agent_id
        self.model_name = model_name
        self.accuracy_pct = float(accuracy_pct) if accuracy_pct else None
        self.sample_size = sample_size
        self.status = status
        self.can_rank = can_rank

    def to_dict(self) -> dict[str, Any]:
        return {
            "rank": self.rank,
            "agent_id": self.agent_id,
            "model_name": self.model_name,
            "accuracy_pct": self.accuracy_pct,
            "sample_size": self.sample_size,
            "status": self.status,
            "can_rank": self.can_rank,
        }


class BrierScoreTimeSeriesPoint:
    """Brier Score 时间序列点"""

    def __init__(
        self,
        timestamp: dt,
        agent_id: str,
        brier_score: Decimal | None,
        sample_count: int,
        is_valid: bool,
    ):
        self.timestamp = timestamp
        self.agent_id = agent_id
        self.brier_score = float(brier_score) if brier_score else None
        self.sample_count = sample_count
        self.is_valid = is_valid

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "agent_id": self.agent_id,
            "brier_score": self.brier_score,
            "sample_count": self.sample_count,
            "is_valid": self.is_valid,
        }


class RuleEffectivenessRankItem:
    """规则有效性排名项"""

    def __init__(
        self,
        rank: int,
        rule_id: str,
        accuracy_pct: Decimal,
        triggered_count: int,
        correct_count: int,
        status: str,
        can_rank: bool,
    ):
        self.rank = rank
        self.rule_id = rule_id
        self.accuracy_pct = float(accuracy_pct) if accuracy_pct else None
        self.triggered_count = triggered_count
        self.correct_count = correct_count
        self.status = status
        self.can_rank = can_rank

    def to_dict(self) -> dict[str, Any]:
        return {
            "rank": self.rank,
            "rule_id": self.rule_id,
            "accuracy_pct": self.accuracy_pct,
            "triggered_count": self.triggered_count,
            "correct_count": self.correct_count,
            "status": self.status,
            "can_rank": self.can_rank,
        }


# ============================================================================
# API 查询服务
# ============================================================================


class EvaluationApiService:
    """评估数据 API 服务"""

    @staticmethod
    def get_prediction_accuracy_ranking(
        db: Session,
        limit: int = 20,
        window_days: int = 7,
    ) -> list[PredictionAccuracyRankItem]:
        """
        获取预测准确率排行

        按 Agent × 模型分组，计算准确率，按准确率降序排列

        Args:
            db: 数据库会话
            limit: 返回前 N 项
            window_days: 聚合时间窗口（天）

        Returns:
            排行列表
        """
        logger.info(
            "Fetching prediction accuracy ranking",
            extra={"limit": limit, "window_days": window_days},
        )

        try:
            # 从 prediction_evaluations 查询评估结果
            # TODO: 需要先关联 Prediction 表以获取 agent_id 和 model_name
            # 现在仅返回示例数据
            logger.warning(
                "Accuracy ranking API: Need agent_id/model_name fields in Prediction table"
            )

            return []

        except Exception as e:
            logger.error(
                f"Failed to fetch accuracy ranking: {e!s}",
                exc_info=True,
            )
            return []

    @staticmethod
    def get_brier_score_timeseries(
        db: Session,
        agent_id: str,
        interval_hours: int = 1,
        lookback_days: int = 7,
    ) -> list[BrierScoreTimeSeriesPoint]:
        """
        获取 Brier Score 时间序列

        按指定时间间隔聚合，计算平均 Brier Score

        Args:
            db: 数据库会话
            agent_id: Agent ID
            interval_hours: 时间间隔（小时）
            lookback_days: 回溯天数

        Returns:
            时间序列数据
        """
        logger.info(
            "Fetching Brier score timeseries",
            extra={"agent_id": agent_id, "interval_hours": interval_hours},
        )

        try:
            # TODO: 实现时间序列聚合逻辑
            logger.warning("Brier timeseries API: Implementation pending")
            return []

        except Exception as e:
            logger.error(
                f"Failed to fetch Brier timeseries: {e!s}",
                exc_info=True,
            )
            return []

    @staticmethod
    def get_rule_effectiveness_ranking(
        db: Session,
        limit: int = 20,
        window_days: int = 7,
    ) -> list[RuleEffectivenessRankItem]:
        """
        获取规则有效性排名

        从 anomaly_evaluations 表聚合，按准确率排序

        Args:
            db: 数据库会话
            limit: 返回前 N 项
            window_days: 聚合时间窗口

        Returns:
            排名列表
        """
        logger.info(
            "Fetching rule effectiveness ranking",
            extra={"limit": limit, "window_days": window_days},
        )

        try:
            cutoff_time = clock_now() - timedelta(days=window_days)

            # 查询 anomaly_evaluations 表
            stmt = (
                select(AnomalyEvaluation)
                .where(AnomalyEvaluation.created_at >= cutoff_time)
                .order_by(AnomalyEvaluation.accuracy.desc(), AnomalyEvaluation.created_at.desc())
                .limit(limit)
            )

            result = db.execute(stmt)
            evaluations = result.scalars().all()

            # 转换为排行项
            items = []
            for idx, eval_obj in enumerate(evaluations, start=1):
                item = RuleEffectivenessRankItem(
                    rank=idx,
                    rule_id=eval_obj.rule_id,
                    accuracy_pct=eval_obj.accuracy,
                    triggered_count=eval_obj.triggered_count,
                    correct_count=eval_obj.correct_count,
                    status=eval_obj.confidence_level or "UNKNOWN",
                    can_rank=not eval_obj.is_insufficient_sample,
                )
                items.append(item)

            logger.info(f"Fetched {len(items)} rules for ranking")
            return items

        except Exception as e:
            logger.error(
                f"Failed to fetch rule effectiveness ranking: {e!s}",
                exc_info=True,
            )
            return []

    @staticmethod
    def get_asset_performance_heatmap(
        db: Session,
        window_days: int = 7,
    ) -> dict:
        """
        获取资产表现热力图数据

        按资产分组，计算准确率，用于热力图展示

        Returns:
            {
                "symbols": ["BTCUSDT", "ETHUSDT", ...],
                "agents": ["agent_001", "agent_002", ...],
                "data": [
                    {"symbol": "BTCUSDT", "agent": "agent_001", "accuracy": 65.5},
                    ...
                ]
            }
        """
        logger.info("Fetching asset performance heatmap", extra={"window_days": window_days})

        try:
            # TODO: 需要关联 Prediction 表获取 symbol 和 agent_id
            logger.warning("Asset heatmap API: Need agent_id in Prediction table")

            return {
                "symbols": [],
                "agents": [],
                "data": [],
            }

        except Exception as e:
            logger.error(
                f"Failed to fetch asset heatmap: {e!s}",
                exc_info=True,
            )
            return {"symbols": [], "agents": [], "data": []}

    @staticmethod
    def get_evaluation_summary(db: Session) -> dict[str, Any]:
        """
        获取评估系统总体统计

        Returns:
            {
                "total_predictions": int,
                "evaluated": int,
                "pending": int,
                "accuracy_avg": float,
                "brier_avg": float,
                "last_evaluation_at": datetime,
                "next_evaluation_at": datetime,
            }
        """
        logger.info("Fetching evaluation summary")

        try:
            # 查询预测统计
            predictions_stmt = select(func.count(Prediction.prediction_id))
            result = db.execute(predictions_stmt)
            total_predictions = result.scalar() or 0

            # 查询已评估统计
            evaluations_stmt = select(func.count(PredictionEvaluation.evaluation_id))
            result = db.execute(evaluations_stmt)
            evaluated = result.scalar() or 0

            # 查询待评估
            pending_stmt = select(func.count(Prediction.prediction_id)).where(
                Prediction.evaluation_status == "PENDING"
            )
            result = db.execute(pending_stmt)
            pending = result.scalar() or 0

            # 查询准确率平均值
            # direction_is_correct 为 boolean：PostgreSQL 不允许 CAST(bool AS FLOAT)，
            # 用 CASE 显式映射为 1.0/0.0 后取平均（两种方言均合法）。
            accuracy_stmt = (
                select(
                    func.avg(
                        case(
                            (PredictionEvaluation.direction_is_correct.is_(True), 1.0),
                            else_=0.0,
                        )
                    )
                )
                .where(PredictionEvaluation.is_valid.is_(True))
                .where(PredictionEvaluation.direction_is_correct.is_not(None))
            )
            result = db.execute(accuracy_stmt)
            accuracy_ratio = result.scalar()
            # 无有效样本时 avg() 返回 NULL，必须保持 None（前端渲染 `—`），不得当成 0
            accuracy_avg = float(accuracy_ratio) * 100 if accuracy_ratio is not None else None

            # 查询 Brier 平均值
            brier_stmt = select(func.avg(PredictionEvaluation.brier_score)).where(
                PredictionEvaluation.brier_is_valid.is_(True)
            )
            result = db.execute(brier_stmt)
            brier_avg = result.scalar()

            # 最后评估时刻
            last_eval_stmt = select(func.max(PredictionEvaluation.evaluated_at))
            result = db.execute(last_eval_stmt)
            last_evaluation_at = result.scalar()

            logger.info(
                "Evaluation summary",
                extra={
                    "total": total_predictions,
                    "evaluated": evaluated,
                    "pending": pending,
                },
            )

            return {
                "total_predictions": total_predictions,
                "evaluated": evaluated,
                "pending": pending,
                "accuracy_avg": accuracy_avg,
                "brier_avg": float(brier_avg) if brier_avg is not None else None,
                "last_evaluation_at": last_evaluation_at.isoformat()
                if isinstance(last_evaluation_at, dt)
                else None,
                "next_evaluation_at": (clock_now() + timedelta(minutes=5)).isoformat(),
            }

        except Exception as e:
            # 过去这里返回 200 + {"status":"error"}，前端会把错误对象当成
            # 正常的 summary 渲染（读到 undefined 后崩溃）。改为抛标准错误，
            # 由统一异常处理器返回 31.2 定义的失败响应体。
            logger.error(
                f"Failed to fetch evaluation summary: {e!s}",
                exc_info=True,
            )
            raise AICryptoError(
                ErrorCode.COMMON_INTERNAL_ERROR,
                message="获取评估汇总失败",
            ) from e
