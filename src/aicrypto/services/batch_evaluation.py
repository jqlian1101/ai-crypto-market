"""
批量评估任务：从预测表获取待评估预测，调用聚合器，写入结果

用于定时任务（如每 5 分钟运行一次）
"""

from collections.abc import Callable, Sequence
from datetime import UTC, timedelta
from datetime import datetime as dt
from decimal import Decimal
from typing import ClassVar
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aicrypto.common.clock import now as clock_now
from aicrypto.common.errors import AICryptoError, ErrorCode
from aicrypto.config.settings import get_settings
from aicrypto.domain.evaluation.anomaly_outcome import (
    AnomalyOutcomeStatus,
    OutcomeCandle,
    dedupe_overlapping_windows,
    evaluate_anomaly_outcome,
    evaluation_timeframe,
    horizon_delta,
    parse_horizons,
)
from aicrypto.domain.evaluation.evaluation_spec import (
    EVALUATOR_VERSION,
    SampleSizeStatus,
    assess_sample_size,
)
from aicrypto.domain.market.quality import TIMEFRAME_SECONDS
from aicrypto.infrastructure.database.models.anomaly import AnomalyEvent
from aicrypto.infrastructure.database.models.evaluation import (
    AnomalyEvaluation,
    PredictionEvaluation,
)
from aicrypto.infrastructure.database.models.market import MarketCandle
from aicrypto.infrastructure.logging import get_logger
from aicrypto.services.evaluation_aggregator import EvaluationAggregator
from aicrypto.services.evaluation_api import (
    EvaluationApiService,
    PredictionEvaluationRow,
    sample_status,
)
from aicrypto.services.prediction_manager import PredictionManager

logger = get_logger(__name__)

#: 异动规则评估的默认窗口长度（天）。与 ``ANOMALY_EVAL_HORIZONS`` 不同：
#: 后者是「异动后 1h/4h 表现」的事后口径，本窗口是规则 × 资产有效性统计的聚合窗口。
ANOMALY_EVALUATION_WINDOW_DAYS = 7


def _anomaly_evaluation_window(as_of: dt, window_days: int) -> tuple[dt, dt]:
    """返回对齐到 UTC 自然日边界的评估窗口 ``[start, end)``。

    ``end`` 取 ``as_of`` 所在 UTC 日的 0 点：只统计已经完整流逝的时段，
    避免半天数据在当天被反复改写。同一天内的多次调度运行得到**同一个**
    窗口，因此重复执行只会 upsert 同一批 ``evaluation_id``，不会每轮新增行。
    """
    if window_days < 1:
        raise ValueError(f"window_days must be >= 1, got {window_days}")
    end = as_of.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return end - timedelta(days=window_days), end


def _anomaly_evaluation_id(
    *,
    rule_id: str,
    symbol: str,
    market_type: str,
    horizon: str,
    rule_version: str,
    window_start: dt,
    window_end: dt,
) -> str:
    """确定性的评估 ID（规则 × 规则版本 × 资产 × 市场 × horizon × 窗口）。

    表上 ``evaluation_id`` 是主键，唯一约束 ``uq_anomaly_eval_group_window``
    与之互为兜底：同一分组、同一窗口永远得到同一 ID，重复执行只 upsert。
    不含口径版本：版本变更时原地更新 ``evaluator_version``，避免同一窗口
    因版本升级出现两行而在按规则汇总时被重复计数。
    """
    return (
        f"aeval:{rule_id}:{rule_version}:{symbol}:{market_type}:{horizon}:"
        f"{window_start:%Y%m%dT%H%M%SZ}:{window_end:%Y%m%dT%H%M%SZ}"
    )


def _dedupe_events_by_fingerprint(events: Sequence[AnomalyEvent]) -> list[AnomalyEvent]:
    """同一 ``fingerprint`` 只保留一次触发（取最小 revision 的行）。

    首投（revision 0）与 AI 解读升级行（revision 1）是**同一事件**的两轮投递，
    按行数计触发会让「有过 AI 解读的规则」触发数翻倍、有效率被稀释。
    """
    by_fingerprint: dict[str, AnomalyEvent] = {}
    for event in events:
        current = by_fingerprint.get(event.fingerprint)
        if current is None or event.revision < current.revision:
            by_fingerprint[event.fingerprint] = event
    return sorted(by_fingerprint.values(), key=lambda event: (event.detected_at, event.fingerprint))


class BatchEvaluationService:
    """批量评估服务"""

    @staticmethod
    def evaluate_batch(
        db: Session,
        limit: int = 100,
        as_of: dt | None = None,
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
            as_of = clock_now()

        stats = {
            "marked_expired": 0,
            "evaluated": 0,
            "failed": 0,
            "skipped": 0,
        }

        # 第 1 步：标记已过期的预测
        try:
            marked_count = PredictionManager.mark_expired(db, as_of=as_of)
            stats["marked_expired"] = marked_count
            logger.info(f"Marked {marked_count} predictions as expired")
        except Exception as e:
            logger.error(f"Failed to mark expired predictions: {e!s}", exc_info=True)
            return stats

        # 第 2 步：获取待评估预测
        try:
            pending_predictions = PredictionManager.get_pending_evaluations(db, limit=limit)
            logger.info(f"Got {len(pending_predictions)} pending predictions")
        except Exception as e:
            logger.error(f"Failed to get pending predictions: {e!s}", exc_info=True)
            return stats

        # 第 3 步：逐条评估
        for prediction in pending_predictions:
            try:
                # 更新为评估中
                PredictionManager.update_evaluation_status(
                    db, prediction.prediction_id, "EVALUATING"
                )

                # 调用聚合器
                eval_result = EvaluationAggregator.evaluate_prediction(db, prediction, as_of=as_of)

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
                        created_at=clock_now(),
                    )
                    db.add(evaluation_record)

                    # 更新为完成
                    PredictionManager.update_evaluation_status(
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
                    PredictionManager.update_evaluation_status(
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
                # 更新为失败（状态回写失败不应掩盖原始评估异常）
                try:
                    PredictionManager.update_evaluation_status(
                        db, prediction.prediction_id, "FAILED"
                    )
                except Exception:
                    logger.warning(
                        "Failed to mark prediction as FAILED",
                        exc_info=True,
                        extra={"prediction_id": prediction.prediction_id},
                    )

                stats["failed"] += 1

                logger.error(
                    f"Evaluation failed for {prediction.prediction_id}: {e!s}",
                    exc_info=True,
                    extra={"prediction_id": prediction.prediction_id},
                )

        # 提交所有更新
        try:
            db.commit()
        except Exception as e:
            logger.error(f"Failed to commit batch evaluation: {e!s}", exc_info=True)
            db.rollback()
            stats["failed"] += stats["evaluated"] + stats["skipped"]
            stats["evaluated"] = 0
            stats["skipped"] = 0

        logger.info(
            "Batch evaluation complete",
            extra={
                "marked_expired": stats["marked_expired"],
                "evaluated": stats["evaluated"],
                "skipped": stats["skipped"],
                "failed": stats["failed"],
            },
        )

        return stats

    @staticmethod
    def evaluate_anomaly_rules(
        db: Session,
        as_of: dt | None = None,
        window_days: int = ANOMALY_EVALUATION_WINDOW_DAYS,
        horizons: Sequence[str] | None = None,
    ) -> dict:
        """按窗口/规则/资产/horizon 评估异动后方向并写入 ``anomaly_evaluations``（幂等）。

        评估口径（详见 ``domain/evaluation/anomaly_outcome.py``）：

        - 分组键：``(rule_id, rule_version, symbol, market_type, horizon)``。
          **每个 horizon 独立成行**：1h 与 4h 的窗口长度不同，方向命中不可比，
          绝不把两者混合成一个准确率。
        - ``triggered_count``：窗口内**去重后**的事件数。同一 ``fingerprint``
          的多个 revision 行（首投 + AI 解读）是同一事件，只算一次。
        - ``sample_size``：到期、方向明确、基准/终点价齐全且无缺口、
          并通过重叠窗口去重的样本数。
        - ``correct_count``：其中市场方向与规则主张一致（UP 后涨 / DOWN 后跌，
          且 |收益| > θ）的数量。
        - ``accuracy = correct_count / sample_size``，仅在样本量达到
          PRD 33.6 的 ``direction_accuracy`` 门槛时写入；不足时为 ``None``。
        - ``skipped_count = triggered_count - sample_size``（未到期、缺口、
          无方向、重叠剔除都计入）。

        幂等：``evaluation_id`` 由分组与窗口确定性生成，逐行先查后 upsert；
        唯一约束 ``uq_anomaly_eval_group_window`` 兜底。
        数据库异常直接上抛（不吞），由调用方决定是否回滚。

        Args:
            db: 数据库会话（不在此提交事务）。
            as_of: 评估基准时刻，默认 ``clock_now()``；窗口按 UTC 自然日对齐。
            window_days: 聚合窗口长度（天）。
            horizons: 事后评估窗口；默认读 ``ANOMALY_EVAL_HORIZONS``。

        Returns:
            ``{"window_start", "window_end", "horizons", "groups", "inserted", "updated"}``。
        """
        if as_of is None:
            as_of = clock_now()
        if horizons is None:
            settings = get_settings()
            horizons = parse_horizons(settings.ANOMALY_EVAL_HORIZONS)
        horizons = tuple(horizons)
        window_start, window_end = _anomaly_evaluation_window(as_of, window_days)
        max_horizon = max(horizon_delta(horizon) for horizon in horizons)

        events = BatchEvaluationService._load_window_events(db, window_start, window_end)
        candles_by_series = BatchEvaluationService._load_outcome_candles(
            db,
            events=events,
            horizons=horizons,
            window_start=window_start,
            window_end=window_end,
            as_of=as_of,
            max_horizon=max_horizon,
        )

        grouped: dict[tuple[str, str, str, str, str], list[AnomalyEvent]] = {}
        for event in events:
            for horizon in horizons:
                key = (
                    str(event.rule_id),
                    str(event.rule_version),
                    str(event.symbol),
                    str(event.market_type),
                    horizon,
                )
                grouped.setdefault(key, []).append(event)

        inserted = 0
        updated = 0
        for key in sorted(grouped):
            rule_id, rule_version, symbol, market_type, horizon = key
            group_events = _dedupe_events_by_fingerprint(grouped[key])
            outcome_candles = candles_by_series.get(
                (symbol, market_type, evaluation_timeframe(horizon)), []
            )

            evaluated: list[tuple[dt, dt, bool]] = []
            for event in group_events:
                outcome = evaluate_anomaly_outcome(
                    direction=event.direction,
                    detected_at=event.detected_at,
                    horizon=horizon,
                    candles=outcome_candles,
                    as_of=as_of,
                )
                if outcome.status is AnomalyOutcomeStatus.EVALUATED:
                    evaluated.append(
                        (
                            event.detected_at,
                            event.detected_at + horizon_delta(horizon),
                            bool(outcome.is_correct),
                        )
                    )

            kept = dedupe_overlapping_windows([(start, end) for start, end, _ in evaluated])
            sample = [evaluated[index] for index in kept]
            sample_size = len(sample)
            correct_count = sum(1 for _, _, is_correct in sample if is_correct)
            triggered_count = len(group_events)
            skipped_count = triggered_count - sample_size

            confidence = assess_sample_size(sample_size, "direction_accuracy")
            is_insufficient = confidence is SampleSizeStatus.INSUFFICIENT
            accuracy = None if is_insufficient else Decimal(correct_count) / Decimal(sample_size)

            evaluation_id = _anomaly_evaluation_id(
                rule_id=rule_id,
                rule_version=rule_version,
                symbol=symbol,
                market_type=market_type,
                horizon=horizon,
                window_start=window_start,
                window_end=window_end,
            )
            values = {
                "rule_id": rule_id,
                "rule_version": rule_version,
                "symbol": symbol,
                "market_type": market_type,
                "horizon": horizon,
                "window_start": window_start,
                "window_end": window_end,
                "triggered_count": triggered_count,
                "correct_count": correct_count,
                "skipped_count": skipped_count,
                "accuracy": accuracy,
                "sample_size": sample_size,
                "is_insufficient_sample": is_insufficient,
                "confidence_level": confidence.value,
                "evaluator_version": EVALUATOR_VERSION,
            }

            existing = db.get(AnomalyEvaluation, evaluation_id)
            if existing is None:
                db.add(
                    AnomalyEvaluation(
                        evaluation_id=evaluation_id,
                        **values,
                        created_at=clock_now(),
                    )
                )
                inserted += 1
            else:
                for field, value in values.items():
                    setattr(existing, field, value)
                updated += 1

        logger.info(
            "Anomaly rule evaluation complete",
            extra={
                "window_start": window_start.isoformat(),
                "window_end": window_end.isoformat(),
                "horizons": list(horizons),
                "groups": len(grouped),
                "inserted": inserted,
                "updated": updated,
            },
        )

        return {
            "window_start": window_start,
            "window_end": window_end,
            "horizons": list(horizons),
            "groups": len(grouped),
            "inserted": inserted,
            "updated": updated,
        }

    @staticmethod
    def _load_window_events(db: Session, window_start: dt, window_end: dt) -> list[AnomalyEvent]:
        """窗口内全部异动事件行（含 revision），按检测时刻升序。"""
        stmt = (
            select(AnomalyEvent)
            .where(
                AnomalyEvent.detected_at >= window_start,
                AnomalyEvent.detected_at < window_end,
            )
            .order_by(
                AnomalyEvent.rule_id,
                AnomalyEvent.symbol,
                AnomalyEvent.market_type,
                AnomalyEvent.detected_at,
                AnomalyEvent.fingerprint,
                AnomalyEvent.revision,
            )
        )
        return list(db.scalars(stmt).all())

    @staticmethod
    def _load_outcome_candles(
        db: Session,
        *,
        events: list[AnomalyEvent],
        horizons: Sequence[str],
        window_start: dt,
        window_end: dt,
        as_of: dt,
        max_horizon: timedelta,
    ) -> dict[tuple[str, str, str], list[OutcomeCandle]]:
        """按 ``(symbol, market_type, timeframe)`` 一次取齐评估所需已收盘 K 线。

        - 只读 ``close_time <= min(as_of, window_end + max_horizon)`` 的 K 线：
          窗口终点之后的数据一律不读（无未来函数），未到期的 horizon 也不会
          被未来 K 线提前判定；
        - 起点回退一根 K 线，保证 ``detected_at`` 之前能找到基准价。
        """
        series = {
            (str(event.symbol), str(event.market_type), evaluation_timeframe(horizon))
            for event in events
            for horizon in horizons
        }
        if not series:
            return {}

        cutoff = min(as_of, window_end + max_horizon)
        loaded: dict[tuple[str, str, str], list[OutcomeCandle]] = {}
        for symbol, market_type, timeframe in sorted(series):
            step = timedelta(seconds=TIMEFRAME_SECONDS[timeframe])
            stmt = (
                select(MarketCandle.close_time, MarketCandle.close)
                .where(
                    MarketCandle.exchange == "binance",
                    MarketCandle.symbol == symbol,
                    MarketCandle.market_type == market_type,
                    MarketCandle.timeframe == timeframe,
                    MarketCandle.is_closed.is_(True),
                    MarketCandle.close_time >= window_start - step,
                    MarketCandle.close_time <= cutoff,
                )
                .order_by(MarketCandle.close_time)
            )
            loaded[(symbol, market_type, timeframe)] = [
                OutcomeCandle(
                    open_time=close_time - step,
                    close_time=close_time,
                    close=close,
                )
                for close_time, close in db.execute(stmt).all()
            ]
        return loaded

    #: 支持的预测分组维度
    _PREDICTION_GROUP_KEYS: ClassVar[dict[str, Callable[[PredictionEvaluationRow], str | None]]] = {
        "agent": lambda row: row.agent_id,
        "model": lambda row: row.model_name,
        "symbol": lambda row: row.symbol,
    }

    @staticmethod
    def _summarize_prediction_group(key: str, rows: list[PredictionEvaluationRow]) -> dict:
        """把同一分组的评估行汇总为统一指标结构。"""
        direction_rows = [r for r in rows if r.direction_is_correct is not None]
        correct_count = sum(1 for r in direction_rows if r.direction_is_correct)
        sample_size = len(direction_rows)

        brier_values = [
            Decimal(r.brier_score) for r in rows if r.brier_is_valid and r.brier_score is not None
        ]
        brier_score = sum(brier_values) / Decimal(len(brier_values)) if brier_values else None
        status = sample_status(sample_size)

        return {
            "key": key,
            "accuracy_pct": (
                float(Decimal(correct_count) / Decimal(sample_size) * 100) if sample_size else None
            ),
            "sample_size": sample_size,
            "correct_count": correct_count,
            "brier_score": float(brier_score) if brier_score is not None else None,
            "brier_sample_size": len(brier_values),
            "status": status,
            "can_rank": status == "SUFFICIENT",
        }

    @staticmethod
    def _aggregate_rule_group(db: Session, cutoff_time: dt) -> list[dict]:
        """从 AnomalyEvaluation 按 ``(rule_id, horizon)`` 聚合。

        **每个 horizon 单独一行**，绝不把 1h 与 4h 的样本/正确数相加：
        ``accuracy_pct`` 永远来自同一 horizon 的 ``correct / sample``。
        窗口内的多行（不同 window_start、不同 rule_version）累加计数。
        """
        stmt = (
            select(
                AnomalyEvaluation.rule_id,
                AnomalyEvaluation.horizon,
                func.sum(AnomalyEvaluation.triggered_count),
                func.sum(AnomalyEvaluation.correct_count),
                func.sum(AnomalyEvaluation.sample_size),
            )
            .where(
                AnomalyEvaluation.window_start >= cutoff_time,
                # 口径升级前的历史行没有 horizon，不能与任一 horizon 混算。
                AnomalyEvaluation.horizon.is_not(None),
            )
            .group_by(AnomalyEvaluation.rule_id, AnomalyEvaluation.horizon)
            .order_by(AnomalyEvaluation.rule_id, AnomalyEvaluation.horizon)
        )

        results = []
        for rule_id, horizon, triggered, correct, samples in db.execute(stmt).all():
            sample_size = int(samples or 0)
            correct_count = int(correct or 0)
            accuracy_pct = correct_count / sample_size * 100 if sample_size else None
            status = sample_status(sample_size)
            results.append(
                {
                    "key": f"{rule_id}@{horizon}",
                    "rule_id": rule_id,
                    "horizon": horizon,
                    "accuracy_pct": accuracy_pct,
                    "sample_size": sample_size,
                    "correct_count": correct_count,
                    "triggered_count": int(triggered or 0),
                    "brier_score": None,
                    "status": status,
                    "can_rank": status == "SUFFICIENT",
                }
            )
        return results

    @staticmethod
    def aggregate_metrics_by_group(
        db: Session,
        group_by: str = "agent",
        window_days: int = 7,
    ) -> dict:
        """按指定维度聚合评估指标。

        支持 ``agent`` / ``model`` / ``symbol``（从预测评估聚合）与 ``rule``
        （从 ``AnomalyEvaluation`` 聚合）。每组返回明确的指标结构：
        ``accuracy_pct``、``sample_size``、``correct_count``、``brier_score``
        （不可用时为 ``None``）、``status``、``can_rank``；``rule`` 组额外带
        ``triggered_count``。

        Args:
            db: 数据库会话
            group_by: 分组维度（agent / model / symbol / rule）
            window_days: 聚合时间窗口（天）

        Raises:
            ValueError: 未知的 ``group_by``。
            AICryptoError: 数据库查询失败。
        """
        if group_by not in {*BatchEvaluationService._PREDICTION_GROUP_KEYS, "rule"}:
            raise ValueError(
                f"Unsupported group_by: {group_by!r}; "
                "expected one of 'agent', 'model', 'symbol', 'rule'"
            )

        cutoff_time = clock_now() - timedelta(days=window_days)

        try:
            if group_by == "rule":
                groups = BatchEvaluationService._aggregate_rule_group(db, cutoff_time)
            else:
                key_fn = BatchEvaluationService._PREDICTION_GROUP_KEYS[group_by]
                rows = EvaluationApiService._load_prediction_evaluation_rows(db, cutoff_time)
                bucketed: dict[str, list[PredictionEvaluationRow]] = {}
                for row in rows:
                    key = key_fn(row)
                    if key is None:
                        continue
                    bucketed.setdefault(str(key), []).append(row)
                groups = [
                    BatchEvaluationService._summarize_prediction_group(key, member_rows)
                    for key, member_rows in sorted(bucketed.items())
                ]
                groups.sort(
                    key=lambda g: (
                        -(g["accuracy_pct"] if g["accuracy_pct"] is not None else -1),
                        -g["sample_size"],
                        g["key"],
                    )
                )
        except AICryptoError:
            raise
        except Exception as e:
            logger.error(
                f"Failed to aggregate metrics by {group_by}: {e!s}",
                exc_info=True,
            )
            raise AICryptoError(
                ErrorCode.COMMON_INTERNAL_ERROR,
                message="聚合评估指标失败",
            ) from e

        return {
            "group_by": group_by,
            "window_days": window_days,
            "groups": groups,
        }
