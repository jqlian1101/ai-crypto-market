"""
批量评估任务：从预测表获取待评估预测，调用聚合器，写入结果

用于定时任务（如每 5 分钟运行一次）
"""

from datetime import datetime as dt
from typing import Optional
from uuid import uuid4

from sqlalchemy import and_, insert, update, select
from sqlalchemy.ext.asyncio import AsyncSession

from aicrypto.infrastructure.logging import get_logger
from aicrypto.infrastructure.database.models.evaluation import (
    Prediction,
    PredictionEvaluation,
    AnomalyEvaluation,
)
from aicrypto.services.evaluation_aggregator import EvaluationAggregator
from aicrypto.services.prediction_manager import PredictionManager

logger = get_logger(__name__)


class BatchEvaluationService:
    """批量评估服务"""

    @staticmethod
    async def evaluate_batch(
        db: AsyncSession,
        limit: int = 100,
        as_of: Optional[dt] = None,
    ) -> dict:
        """
        批量评估已到期的预测

        流程：
        1. 标记所有已到期的预测
        2. 获取待评估预测列表（PENDING 状态）
        3. 对每条预测调用评估聚合器
        4. 写入 prediction_evaluations 表（待实现）
        5. 更新预测状态为 COMPLETED

        Args:
            db: 数据库会话
            limit: 单次评估的最大预测数
            as_of: 评估时刻基准

        Returns:
            统计字典：{
                'marked_expired': int,
                'evaluated': int,
                'failed': int,
                'skipped': int,
            }
        """
        if as_of is None:
            as_of = dt.utcnow()

        stats = {
            "marked_expired": 0,
            "evaluated": 0,
            "failed": 0,
            "skipped": 0,
        }

        # 第 1 步：标记已过期的预测
        try:
            marked_count = await PredictionManager.mark_expired(db, as_of=as_of)
            stats["marked_expired"] = marked_count
            logger.info(f"Marked {marked_count} predictions as expired")
        except Exception as e:
            logger.error(f"Failed to mark expired predictions: {str(e)}", exc_info=True)
            return stats

        # 第 2 步：获取待评估预测
        try:
            pending_predictions = await PredictionManager.get_pending_evaluations(
                db, limit=limit
            )
            logger.info(f"Got {len(pending_predictions)} pending predictions")
        except Exception as e:
            logger.error(f"Failed to get pending predictions: {str(e)}", exc_info=True)
            return stats

        # 第 3 步：逐条评估
        for prediction in pending_predictions:
            try:
                # 更新为评估中
                await PredictionManager.update_evaluation_status(
                    db, prediction.prediction_id, "EVALUATING"
                )

                # 调用聚合器
                eval_result = await EvaluationAggregator.evaluate_prediction(
                    db, prediction, as_of=as_of
                )

                # 判定是否有效
                if eval_result.is_valid:
                    # 写入评估结果到数据库
                    evaluation_record = PredictionEvaluation(
                        evaluation_id=f"eval_{uuid4().hex[:16]}",
                        prediction_id=prediction.prediction_id,
                        evaluated_at=as_of,
                        # 方向评估
                        direction_actual_label=eval_result.direction.actual_label.value,
                        direction_predicted=eval_result.direction.predicted_direction.value,
                        direction_is_correct=eval_result.direction.is_correct,
                        return_pct=eval_result.direction.return_pct,
                        # Brier
                        brier_score=eval_result.brier.score,
                        brier_is_valid=eval_result.brier.is_valid,
                        # 区间
                        interval_is_hit=eval_result.interval.is_hit,
                        interval_width_pct=eval_result.interval.interval_width_pct,
                        # MFE/MAE
                        mfe_pct=eval_result.path.mfe_pct,
                        mae_pct=eval_result.path.mae_pct,
                        # 价格误差
                        price_error_mae=eval_result.price_error.mae,
                        price_error_mape=eval_result.price_error.mape,
                        # 有效性
                        is_valid=True,
                        created_at=dt.utcnow(),
                    )
                    db.add(evaluation_record)
                    
                    # 更新为完成
                    await PredictionManager.update_evaluation_status(
                        db, prediction.prediction_id, "COMPLETED"
                    )
                    stats["evaluated"] += 1

                    logger.debug(
                        f"Evaluated {prediction.prediction_id}",
                        extra={
                            "prediction_id": prediction.prediction_id,
                            "is_correct": eval_result.direction.is_correct,
                            "brier_valid": eval_result.brier.is_valid,
                        },
                    )
                else:
                    # 更新为跳过，附带原因
                    await PredictionManager.update_evaluation_status(
                        db,
                        prediction.prediction_id,
                        "SKIPPED",
                        skip_reason=eval_result.skip_reason,
                    )
                    stats["skipped"] += 1

                    logger.warning(
                        f"Skipped {prediction.prediction_id}: {eval_result.skip_reason}",
                        extra={
                            "prediction_id": prediction.prediction_id,
                            "skip_reason": eval_result.skip_reason,
                        },
                    )

            except Exception as e:
                # 更新为失败
                try:
                    await PredictionManager.update_evaluation_status(
                        db, prediction.prediction_id, "FAILED"
                    )
                except:
                    pass

                stats["failed"] += 1

                logger.error(
                    f"Evaluation failed for {prediction.prediction_id}: {str(e)}",
                    exc_info=True,
                    extra={"prediction_id": prediction.prediction_id},
                )

        # 提交所有更新
        try:
            await db.commit()
        except Exception as e:
            logger.error(f"Failed to commit batch evaluation: {str(e)}", exc_info=True)
            await db.rollback()
            stats["failed"] += stats["evaluated"] + stats["skipped"]
            stats["evaluated"] = 0
            stats["skipped"] = 0

        logger.info(
            f"Batch evaluation complete",
            extra={
                "marked_expired": stats["marked_expired"],
                "evaluated": stats["evaluated"],
                "skipped": stats["skipped"],
                "failed": stats["failed"],
            },
        )

        return stats

    @staticmethod
    async def aggregate_metrics_by_group(
        db: AsyncSession,
        group_by: str = "agent",
        window_days: int = 7,
    ) -> dict:
        """
        按指定维度聚合评估指标

        待实现：需要先构建 prediction_evaluations 表

        Args:
            db: 数据库会话
            group_by: 分组维度（agent / model / symbol / rule）
            window_days: 聚合时间窗口（天）

        Returns:
            聚合结果字典
        """
        # TODO: 实现后续的指标聚合
        logger.warning("aggregate_metrics_by_group not yet implemented")
        return {}
