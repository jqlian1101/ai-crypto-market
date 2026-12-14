"""
评估数据 API 服务

提供前端需要的数据查询接口：
- 预测准确率排行
- Brier Score 时间序列
- 规则有效性排名
- 资产表现热力图
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, timedelta
from datetime import datetime as dt
from decimal import Decimal
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from aicrypto.common.clock import now as clock_now
from aicrypto.common.errors import AICryptoError, ErrorCode
from aicrypto.infrastructure.database.models.analysis import AgentRun
from aicrypto.infrastructure.database.models.evaluation import (
    AnomalyEvaluation,
    Prediction,
    PredictionEvaluation,
)
from aicrypto.infrastructure.database.models.report import (
    AnalysisReportRecord,
    AnalysisRunRecord,
)
from aicrypto.infrastructure.logging import get_logger

logger = get_logger(__name__)

#: 样本量门槛（任务口径）：≥30 可排名，≥10 低置信，其余不足。
SUFFICIENT_SAMPLE_SIZE = 30
LOW_CONFIDENCE_SAMPLE_SIZE = 10

#: 缺少派生元数据时的占位值。
UNKNOWN_METADATA = "unknown"


# ============================================================================
# 纯聚合辅助（不访问数据库，便于单测）
# ============================================================================


@dataclass(frozen=True, slots=True)
class PredictionEvaluationRow:
    """一条有效预测评估 + 其派生维度（从 Prediction / AnalysisRun / Report / AgentRun 得到）。"""

    prediction_id: str
    evaluated_at: dt
    agent_id: str
    model_name: str
    symbol: str | None
    direction_is_correct: bool | None
    brier_score: Decimal | None
    brier_is_valid: bool


@dataclass(frozen=True, slots=True)
class AccuracyGroup:
    """按 agent 聚合后的准确率分组。"""

    agent_id: str
    model_name: str
    correct_count: int
    sample_size: int

    @property
    def accuracy_pct(self) -> Decimal | None:
        if self.sample_size == 0:
            return None
        return Decimal(self.correct_count) / Decimal(self.sample_size) * 100


@dataclass(frozen=True, slots=True)
class BrierBucket:
    """按时间桶聚合后的 Brier 均值。"""

    bucket_start: dt
    brier_score: Decimal
    sample_count: int

    @property
    def is_valid(self) -> bool:
        return self.sample_count >= 1


def derive_agent_metadata(
    analysis_run_id: str | None,
    agent_run_ids: Sequence[str] | None,
    agent_runs: dict[str, tuple[str, str]],
) -> tuple[str, str]:
    """从 analysis_run → report.agent_run_ids → AgentRun 派生 ``(agent_id, model_name)``。

    ``agent_runs`` 是 ``run_id -> (agent_name, model_id)`` 的映射。
    报告中可能记录多个 AgentRun（例如主分析 + 复核），取第一个能解析出的。
    缺少元数据时退化为 ``(analysis_run_id or 'unknown', 'unknown')``。
    """
    for run_id in agent_run_ids or ():
        resolved = agent_runs.get(run_id)
        if resolved is not None:
            agent_name, model_id = resolved
            return agent_name, model_id
    return (analysis_run_id or UNKNOWN_METADATA), UNKNOWN_METADATA


def sample_status(sample_size: int) -> str:
    """样本量状态：≥30 SUFFICIENT，≥10 LOW_CONFIDENCE，否则 INSUFFICIENT。"""
    if sample_size >= SUFFICIENT_SAMPLE_SIZE:
        return "SUFFICIENT"
    if sample_size >= LOW_CONFIDENCE_SAMPLE_SIZE:
        return "LOW_CONFIDENCE"
    return "INSUFFICIENT"


def aggregate_accuracy_by_agent(rows: Iterable[PredictionEvaluationRow]) -> list[AccuracyGroup]:
    """按 ``agent_id`` 聚合方向准确率，按准确率降序（同率时样本多者优先）。"""
    counters: dict[str, list[int]] = {}
    model_counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    for row in rows:
        if row.direction_is_correct is None:
            continue
        stats = counters.setdefault(row.agent_id, [0, 0])
        stats[1] += 1
        if row.direction_is_correct:
            stats[0] += 1
        model_counts[row.agent_id][row.model_name] += 1

    groups = []
    for agent_id, (correct, total) in counters.items():
        # 同一 agent 可能对应多个模型：取出现次数最多者，平票按名称排序保证确定性。
        models = model_counts[agent_id]
        model_name = min(models, key=lambda name: (-models[name], name))
        groups.append(
            AccuracyGroup(
                agent_id=agent_id,
                model_name=model_name,
                correct_count=correct,
                sample_size=total,
            )
        )

    groups.sort(key=lambda g: (-(g.accuracy_pct or Decimal(0)), -g.sample_size, g.agent_id))
    return groups


def floor_time_bucket(moment: dt, interval_hours: int) -> dt:
    """把时刻向下取整到 ``interval_hours`` 的 UTC 时间桶。"""
    if interval_hours <= 0:
        raise ValueError(f"interval_hours must be positive, got {interval_hours}")
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    epoch = dt(1970, 1, 1, tzinfo=UTC)
    seconds = int((moment.astimezone(UTC) - epoch).total_seconds())
    bucket_seconds = interval_hours * 3600
    return epoch + timedelta(seconds=seconds - seconds % bucket_seconds)


def aggregate_brier_buckets(
    rows: Iterable[PredictionEvaluationRow],
    interval_hours: int,
) -> list[BrierBucket]:
    """仅用有效 Brier 样本，按时间桶求均值与计数，按时间升序返回。"""
    sums: dict[dt, Decimal] = defaultdict(lambda: Decimal(0))
    counts: dict[dt, int] = defaultdict(int)

    for row in rows:
        if not row.brier_is_valid or row.brier_score is None:
            continue
        bucket = floor_time_bucket(row.evaluated_at, interval_hours)
        sums[bucket] += Decimal(row.brier_score)
        counts[bucket] += 1

    buckets = [
        BrierBucket(
            bucket_start=bucket,
            brier_score=sums[bucket] / Decimal(counts[bucket]),
            sample_count=counts[bucket],
        )
        for bucket in sorted(counts)
    ]
    return buckets


def aggregate_asset_heatmap(rows: Iterable[PredictionEvaluationRow]) -> dict[str, Any]:
    """按 ``symbol × agent_id`` 聚合有效方向准确率，返回长表结构。"""
    counters: dict[tuple[str, str], list[int]] = {}
    for row in rows:
        if row.symbol is None or row.direction_is_correct is None:
            continue
        stats = counters.setdefault((row.symbol, row.agent_id), [0, 0])
        stats[1] += 1
        if row.direction_is_correct:
            stats[0] += 1

    symbols = sorted({symbol for symbol, _ in counters})
    agents = sorted({agent for _, agent in counters})
    data = [
        {
            "symbol": symbol,
            "agent": agent,
            "accuracy": round(correct / total, 6),
        }
        for (symbol, agent), (correct, total) in sorted(counters.items())
        if total
    ]
    return {"symbols": symbols, "agents": agents, "data": data}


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
    """规则有效性排名项（按 规则 × horizon 分组，不同 horizon 不可比）"""

    def __init__(
        self,
        rank: int,
        rule_id: str,
        horizon: str | None,
        accuracy_pct: Decimal | None,
        triggered_count: int,
        correct_count: int,
        sample_size: int,
        status: str,
        can_rank: bool,
    ):
        self.rank = rank
        self.rule_id = rule_id
        self.horizon = horizon
        self.accuracy_pct = float(accuracy_pct) if accuracy_pct is not None else None
        self.triggered_count = triggered_count
        self.correct_count = correct_count
        self.sample_size = sample_size
        self.status = status
        self.can_rank = can_rank

    def to_dict(self) -> dict[str, Any]:
        return {
            "rank": self.rank,
            "rule_id": self.rule_id,
            "horizon": self.horizon,
            "accuracy_pct": self.accuracy_pct,
            "triggered_count": self.triggered_count,
            "correct_count": self.correct_count,
            "sample_size": self.sample_size,
            "status": self.status,
            "can_rank": self.can_rank,
        }


# ============================================================================
# API 查询服务
# ============================================================================


class EvaluationApiService:
    """评估数据 API 服务"""

    @staticmethod
    def _load_prediction_evaluation_rows(
        db: Session,
        cutoff_time: dt,
        agent_id: str | None = None,
    ) -> list[PredictionEvaluationRow]:
        """拉取时间窗口内**有效**评估，并派生 agent/model/symbol 维度。

        关联链路：``prediction_evaluations -> predictions -> analysis_runs
        -> analysis_reports -> agent_runs``。元数据缺失时由
        :func:`derive_agent_metadata` 退化，不会丢样本。
        """
        stmt = (
            select(
                PredictionEvaluation.prediction_id,
                PredictionEvaluation.evaluated_at,
                PredictionEvaluation.direction_is_correct,
                PredictionEvaluation.brier_score,
                PredictionEvaluation.brier_is_valid,
                Prediction.symbol,
                Prediction.analysis_run_id,
                AnalysisReportRecord.agent_run_ids,
            )
            .join(Prediction, Prediction.prediction_id == PredictionEvaluation.prediction_id)
            .outerjoin(
                AnalysisRunRecord,
                AnalysisRunRecord.run_id == Prediction.analysis_run_id,
            )
            .outerjoin(
                AnalysisReportRecord,
                AnalysisReportRecord.analysis_id == AnalysisRunRecord.analysis_id,
            )
            .where(PredictionEvaluation.is_valid.is_(True))
            .where(PredictionEvaluation.evaluated_at >= cutoff_time)
        )

        raw_rows = db.execute(stmt).all()

        # 收集 agent_run_ids 后一次性查询 AgentRun，避免 N+1。
        all_run_ids: set[str] = set()
        for raw in raw_rows:
            run_ids = raw.agent_run_ids
            if isinstance(run_ids, list):
                all_run_ids.update(str(run_id) for run_id in run_ids)

        agent_runs: dict[str, tuple[str, str]] = {}
        if all_run_ids:
            agent_stmt = select(AgentRun.run_id, AgentRun.agent_name, AgentRun.model_id).where(
                AgentRun.run_id.in_(all_run_ids)
            )
            for run_id, agent_name, model_id in db.execute(agent_stmt).all():
                agent_runs[str(run_id)] = (str(agent_name), str(model_id))

        rows: list[PredictionEvaluationRow] = []
        for raw in raw_rows:
            resolved_agent_id, model_name = derive_agent_metadata(
                raw.analysis_run_id, raw.agent_run_ids, agent_runs
            )
            if agent_id is not None and resolved_agent_id != agent_id:
                continue
            rows.append(
                PredictionEvaluationRow(
                    prediction_id=raw.prediction_id,
                    evaluated_at=raw.evaluated_at,
                    agent_id=resolved_agent_id,
                    model_name=model_name,
                    symbol=raw.symbol,
                    direction_is_correct=(
                        None if raw.direction_is_correct is None else bool(raw.direction_is_correct)
                    ),
                    brier_score=raw.brier_score,
                    brier_is_valid=bool(raw.brier_is_valid),
                )
            )
        return rows

    @staticmethod
    def get_prediction_accuracy_ranking(
        db: Session,
        limit: int = 20,
        window_days: int = 7,
    ) -> list[PredictionAccuracyRankItem]:
        """获取预测准确率排行。

        按 Agent 分组（``analysis_run -> report.agent_run_ids -> AgentRun`` 派生），
        在评估时间窗口内统计方向准确率，按准确率降序，最多返回 ``limit`` 条。
        每一项都带样本量状态，样本不足的组也会返回（``can_rank`` 为 False），
        由前端决定是否展示。

        Raises:
            AICryptoError: 数据库查询失败（不静默返回空列表）。
        """
        logger.info(
            "Fetching prediction accuracy ranking",
            extra={"limit": limit, "window_days": window_days},
        )

        try:
            cutoff_time = clock_now() - timedelta(days=window_days)
            rows = EvaluationApiService._load_prediction_evaluation_rows(db, cutoff_time)
            groups = aggregate_accuracy_by_agent(rows)[:limit]

            items = []
            for rank, group in enumerate(groups, start=1):
                status = sample_status(group.sample_size)
                items.append(
                    PredictionAccuracyRankItem(
                        rank=rank,
                        agent_id=group.agent_id,
                        model_name=group.model_name,
                        accuracy_pct=group.accuracy_pct,
                        sample_size=group.sample_size,
                        status=status,
                        can_rank=status == "SUFFICIENT",
                    )
                )

            logger.info("Fetched accuracy ranking", extra={"count": len(items)})
            return items

        except AICryptoError:
            raise
        except Exception as e:
            logger.error(
                f"Failed to fetch accuracy ranking: {e!s}",
                exc_info=True,
            )
            raise AICryptoError(
                ErrorCode.COMMON_INTERNAL_ERROR,
                message="获取预测准确率排行失败",
            ) from e

    @staticmethod
    def get_brier_score_timeseries(
        db: Session,
        agent_id: str,
        interval_hours: int = 1,
        lookback_days: int = 7,
    ) -> list[BrierScoreTimeSeriesPoint]:
        """获取 Brier Score 时间序列。

        按 ``agent_id`` 过滤派生元数据，按 ``interval_hours`` 向下取整分桶，
        每个桶输出有效 Brier 的均值与样本数（样本至少 1 才 ``is_valid``）。

        Raises:
            AICryptoError: 数据库查询失败（不静默返回空列表）。
        """
        logger.info(
            "Fetching Brier score timeseries",
            extra={"agent_id": agent_id, "interval_hours": interval_hours},
        )

        try:
            cutoff_time = clock_now() - timedelta(days=lookback_days)
            rows = EvaluationApiService._load_prediction_evaluation_rows(
                db, cutoff_time, agent_id=agent_id
            )
            buckets = aggregate_brier_buckets(rows, interval_hours)

            return [
                BrierScoreTimeSeriesPoint(
                    timestamp=bucket.bucket_start,
                    agent_id=agent_id,
                    brier_score=bucket.brier_score,
                    sample_count=bucket.sample_count,
                    is_valid=bucket.is_valid,
                )
                for bucket in buckets
            ]

        except AICryptoError:
            raise
        except Exception as e:
            logger.error(
                f"Failed to fetch Brier timeseries: {e!s}",
                exc_info=True,
            )
            raise AICryptoError(
                ErrorCode.COMMON_INTERNAL_ERROR,
                message="获取 Brier 时间序列失败",
            ) from e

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

        Raises:
            AICryptoError: 数据库查询失败（不静默返回空列表）。
        """
        logger.info(
            "Fetching rule effectiveness ranking",
            extra={"limit": limit, "window_days": window_days},
        )

        try:
            cutoff_time = clock_now() - timedelta(days=window_days)

            # 按 (rule_id, horizon) 聚合后排序：
            # - 不同 horizon 的准确率不可比，必须分开成行；
            # - 窗口内同一分组可能有多行（不同 window_start / rule_version），
            #   先累加计数再算准确率，避免同一窗口被重复计数；
            # - accuracy 不用 avg：各函数的样本量不同，平均准确率会偏向小样本。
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
                    AnomalyEvaluation.horizon.is_not(None),
                )
                .group_by(AnomalyEvaluation.rule_id, AnomalyEvaluation.horizon)
                .order_by(AnomalyEvaluation.rule_id, AnomalyEvaluation.horizon)
            )

            rows = []
            for rule_id, horizon, triggered, correct, samples in db.execute(stmt).all():
                sample_size = int(samples or 0)
                correct_count = int(correct or 0)
                rows.append(
                    (
                        rule_id,
                        horizon,
                        int(triggered or 0),
                        correct_count,
                        sample_size,
                        (correct_count / sample_size) if sample_size else None,
                    )
                )

            # 可排名的在前，其次按准确率降序、样本量降序，最后按名称稳定排序。
            rows.sort(
                key=lambda row: (
                    row[5] is None,
                    -(row[5] or 0.0),
                    -row[4],
                    row[0],
                    row[1] or "",
                )
            )

            items = []
            for idx, (rule_id, horizon, triggered, correct, sample_size, acc) in enumerate(
                rows[:limit], start=1
            ):
                status = sample_status(sample_size)
                # PRD 33.6.2：INSUFFICIENT 不显示任何百分比，只暴露原始计数。
                show_accuracy = acc is not None and status != "INSUFFICIENT"
                items.append(
                    RuleEffectivenessRankItem(
                        rank=idx,
                        rule_id=rule_id,
                        horizon=horizon,
                        accuracy_pct=Decimal(str(acc)) * 100 if show_accuracy else None,
                        triggered_count=triggered,
                        correct_count=correct,
                        sample_size=sample_size,
                        status=status,
                        can_rank=status == "SUFFICIENT",
                    )
                )

            logger.info(f"Fetched {len(items)} rules for ranking")
            return items

        except AICryptoError:
            raise
        except Exception as e:
            logger.error(
                f"Failed to fetch rule effectiveness ranking: {e!s}",
                exc_info=True,
            )
            raise AICryptoError(
                ErrorCode.COMMON_INTERNAL_ERROR,
                message="获取规则有效性排行失败",
            ) from e

    @staticmethod
    def get_asset_performance_heatmap(
        db: Session,
        window_days: int = 7,
    ) -> dict:
        """获取资产表现热力图数据。

        按 ``symbol × agent_id`` 聚合有效方向准确率，返回长表::

            {
                "symbols": ["BTCUSDT", ...],
                "agents": ["master", ...],
                "data": [{"symbol": "BTCUSDT", "agent": "master", "accuracy": 0.65}, ...],
            }

        ``accuracy`` 为 0–1 的比率（与前端 ``HeatmapCell`` 契约一致）。

        Raises:
            AICryptoError: 数据库查询失败（不静默返回空结构）。
        """
        logger.info("Fetching asset performance heatmap", extra={"window_days": window_days})

        try:
            cutoff_time = clock_now() - timedelta(days=window_days)
            rows = EvaluationApiService._load_prediction_evaluation_rows(db, cutoff_time)
            return aggregate_asset_heatmap(rows)

        except AICryptoError:
            raise
        except Exception as e:
            logger.error(
                f"Failed to fetch asset heatmap: {e!s}",
                exc_info=True,
            )
            raise AICryptoError(
                ErrorCode.COMMON_INTERNAL_ERROR,
                message="获取资产表现热力图失败",
            ) from e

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
