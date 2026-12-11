"""
评估相关的数据库模型（PRD 第 30.9 节：signals / predictions / anomaly_evaluations）
"""

from datetime import datetime as dt
from decimal import Decimal

from sqlalchemy import (
    JSON,
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from aicrypto.infrastructure.database.base import Base, pk, uq

# ============================================================================
# signals 表（PRD 30.9.1）
# ============================================================================


class Signal(Base):
    """
    信号注册表（来自异动规则或其他来源）

    PRD 30.9.1：每条信号包含方向预期、概率、价格区间等，
    与 market_snapshot 关联，冻结基准价后落库。
    """

    __tablename__ = "signals"

    # 主键与基础信息
    signal_id: Mapped[str] = mapped_column(Text, primary_key=True)
    """ 信号唯一标识（通常：规则ID + 时间戳） """

    snapshot_id: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    """ 所属市场快照ID """

    rule_id: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    """ 触发规则（如 'PRICE_PCT_1H_CRIT', 'DER_FUNDING_EXTREME'） """

    # 时间维度
    published_at: Mapped[dt] = mapped_column(nullable=False, index=True)
    """ 信号发布时刻（快照截止时刻） """

    signal_window_start: Mapped[dt] = mapped_column(nullable=False)
    """ 信号分析窗口开始（通常是周期起点，如 1h 窗口） """

    signal_window_end: Mapped[dt] = mapped_column(nullable=False)
    """ 信号分析窗口结束（评估的 t1） """

    prediction_window_start: Mapped[dt] = mapped_column(nullable=False)
    """ 预测窗口开始（评估窗口，可与 signal_window 不同） """

    prediction_window_end: Mapped[dt] = mapped_column(nullable=False)
    """ 预测窗口结束 """

    # 市场信息
    symbol: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    """ 交易对（如 'BTCUSDT'） """

    market_type: Mapped[str] = mapped_column(Text, nullable=False)
    """ 市场类型：SPOT / USDM_FUTURES（CHECK 约束） """

    # 基准价（冻结）
    reference_price: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    """ 评估基准价 P0（已接收的最新成交价，PRD 33.2） """

    reference_price_at: Mapped[dt] = mapped_column(nullable=False)
    """ P0 的成交时刻（用于判定新鲜度）"""

    reference_price_source: Mapped[str] = mapped_column(
        Text, nullable=True
    )  # e.g., 'market_trades', 'websocket'
    """ P0 的数据来源 """

    # 信号内容（方向、概率、区间等）
    direction: Mapped[str] = mapped_column(Text, nullable=False)
    """ 预测方向：UP / DOWN / FLAT / NEUTRAL """

    confidence: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=True)  # e.g., 0.7500
    """ 模型自述置信度（0-1，仅参考，不用于 Brier） """

    scenario_probabilities: Mapped[dict[str, Decimal]] = mapped_column(JSON, nullable=True)
    """ 情景概率分布（{"UP": 0.4, "DOWN": 0.3, "FLAT": 0.3}），用于 Brier Score """

    price_target: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=True)
    """ 点价预测（如果有） """

    price_interval_lower: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=True)
    """ 价格区间下界（评估时冻结，不事后修改） """

    price_interval_upper: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=True)
    """ 价格区间上界 """

    # 元数据与管理
    created_at: Mapped[dt]
    updated_at: Mapped[dt]

    # 表级约束
    __table_args__ = (
        pk("pk_signals", "signal_id"),
        Index("idx_signals_symbol_published", "symbol", "published_at"),
        Index("idx_signals_rule_window", "rule_id", "signal_window_end"),
        CheckConstraint(
            "market_type IN ('SPOT','USDM_FUTURES')",
            name="ck_signals_market_type",
        ),
        CheckConstraint(
            "direction IN ('UP','DOWN','FLAT','NEUTRAL')",
            name="ck_signals_direction",
        ),
        CheckConstraint(
            "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)",
            name="ck_signals_confidence_range",
        ),
    )


# ============================================================================
# predictions 表（PRD 30.9.2）
# ============================================================================


class Prediction(Base):
    """
    预测登记表（来自分析报告或 Agent）

    与 Signal 的关系：
    - 一份分析报告可登记多条预测（若报告包含多个资产或多个时间窗口）
    - 一条预测通常基于一条或多条 Signal
    """

    __tablename__ = "predictions"

    prediction_id: Mapped[str] = mapped_column(Text, primary_key=True)
    """ 预测唯一标识（通常：analysis_run_id + 资产） """

    analysis_run_id: Mapped[str] = mapped_column(
        ForeignKey("analysis_runs.run_id", name="fk_predictions_analysis_run", ondelete="CASCADE"),
        nullable=False,
    )
    """ 所属分析运行ID """

    signal_ids: Mapped[list[str]] = mapped_column(JSON, nullable=True)
    """ 相关 Signal ID 列表（可空，用于追踪） """

    # 时间与市场信息
    published_at: Mapped[dt] = mapped_column(nullable=False, index=True)
    """ 预测发布时刻 """

    symbol: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    """ 交易对 """

    market_type: Mapped[str] = mapped_column(Text, nullable=False)
    """ 市场类型 """

    prediction_window_start: Mapped[dt] = mapped_column(nullable=False)
    prediction_window_end: Mapped[dt] = mapped_column(nullable=False)
    """ 预测窗口范围 """

    # 预测内容（从分析报告提取）
    direction: Mapped[str] = mapped_column(Text, nullable=False)
    """ 方向：UP / DOWN / NEUTRAL """

    confidence: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=True)
    """ 置信度（仅参考） """

    probability_up: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=True)
    probability_down: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=True)
    probability_flat: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=True)
    """ 三分类概率（供 Brier Score 计算） """

    price_target: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=True)
    price_interval_lower: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=True)
    price_interval_upper: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=True)
    """ 价格预测或区间 """

    # 评估所需的基准信息（冻结，来自关联的 Signal）
    reference_price: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=True)
    """ 基准价 P0（评估时刻的最新成交价，来自 Signal，PRD 33.2） """

    reference_price_at: Mapped[dt] = mapped_column(nullable=True)
    """ 基准价的时刻（用于检验新鲜度） """

    # 评估状态
    expiry_at: Mapped[dt] = mapped_column(nullable=False)
    """ 预测到期时刻（评估的 t1） """

    is_expired: Mapped[bool] = mapped_column(default=False, nullable=False)
    """ 是否已到期，用于批量查询 """

    evaluation_status: Mapped[str] = mapped_column(Text, default="PENDING", nullable=False)
    """ 评估状态：PENDING / EVALUATING / COMPLETED / FAILED / SKIPPED """

    evaluation_skip_reason: Mapped[str] = mapped_column(Text, nullable=True)
    """ 若被跳过，原因（如 'SKIPPED_NO_BASE', 'SKIPPED_INSUFFICIENT_DATA'） """

    # 元数据
    created_at: Mapped[dt]
    updated_at: Mapped[dt]

    __table_args__ = (
        pk("pk_predictions", "prediction_id"),
        Index("idx_predictions_symbol_expiry", "symbol", "expiry_at"),
        Index("idx_predictions_analysis_run", "analysis_run_id"),
        Index("idx_predictions_expired", "is_expired", "expiry_at"),
        CheckConstraint("direction IN ('UP','DOWN','NEUTRAL')", name="ck_predictions_direction"),
        CheckConstraint(
            "evaluation_status IN ('PENDING','EVALUATING','COMPLETED','FAILED','SKIPPED')",
            name="ck_predictions_eval_status",
        ),
    )


# ============================================================================
# anomaly_evaluations 表（PRD 30.9.3）
# ============================================================================


class AnomalyEvaluation(Base):
    """
    异动规则评估结果表

    按规则 × 资产 × 时间窗口聚合，用于「规则有效性排名」（PRD 2.4.3）
    """

    __tablename__ = "anomaly_evaluations"

    evaluation_id: Mapped[str] = mapped_column(Text, primary_key=True)
    """ 评估唯一标识 """

    rule_id: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    """ 规则ID """

    symbol: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    """ 资产 """

    market_type: Mapped[str] = mapped_column(Text, nullable=False)
    """ 市场类型 """

    # 时间窗口
    window_start: Mapped[dt] = mapped_column(nullable=False, index=True)
    window_end: Mapped[dt] = mapped_column(nullable=False)
    """ 评估窗口（通常周或月） """

    horizon: Mapped[str | None] = mapped_column(Text, nullable=True)
    """ 事后表现评估窗口（ANOMALY_EVAL_HORIZONS，如 '1h' / '4h'）。

    每个 horizon 独立一行：不同窗口长度的方向命中不可比，绝不能混合汇总。
    历史行（口径升级前写入）为 NULL，不参与按 horizon 的排名。
    """

    rule_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    """ 触发事件的规则版本（``anomaly_events.rule_version``）。

    规则阈值变更会改变触发语义，同一 rule_id 的不同版本必须分开统计。
    """

    # 触发与评估统计
    triggered_count: Mapped[int] = mapped_column(nullable=False, default=0)
    """ 窗口内触发次数 """

    correct_count: Mapped[int] = mapped_column(nullable=False, default=0)
    """ 预测正确次数 """

    skipped_count: Mapped[int] = mapped_column(nullable=False, default=0)
    """ 被跳过（无基准价、无结果等）次数 """

    accuracy: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=True)
    """ 准确率（若样本足够） """

    # 质量指标
    sample_size: Mapped[int] = mapped_column(nullable=False, default=0)
    """ 参与评估的样本数 """

    is_insufficient_sample: Mapped[bool] = mapped_column(default=False)
    """ 是否样本不足（< N_min） """

    confidence_level: Mapped[str] = mapped_column(Text, nullable=True)
    """ 置信度水平：INSUFFICIENT / LOW_CONFIDENCE / SUFFICIENT """

    # 元数据
    evaluator_version: Mapped[str] = mapped_column(Text, default="v1.0.0")
    """ 评估口径版本（用于历史口径变更追踪，PRD 33.8） """

    created_at: Mapped[dt]

    __table_args__ = (
        pk("pk_anomaly_evaluations", "evaluation_id"),
        uq(
            "rule_id",
            "rule_version",
            "symbol",
            "market_type",
            "horizon",
            "window_start",
            "window_end",
            name="uq_anomaly_eval_group_window",
        ),
        Index(
            "idx_anomaly_eval_rule_symbol_window",
            "rule_id",
            "symbol",
            "window_start",
        ),
        CheckConstraint(
            "market_type IN ('SPOT','USDM_FUTURES')",
            name="ck_anomaly_eval_market_type",
        ),
        CheckConstraint(
            "confidence_level IS NULL OR confidence_level IN ('INSUFFICIENT','LOW_CONFIDENCE','SUFFICIENT')",
            name="ck_anomaly_eval_confidence",
        ),
    )


# ============================================================================
# prediction_evaluations 表（PRD 30.9.4）
# ============================================================================


class PredictionEvaluation(Base):
    """
    单条预测的评估结果表

    存储 EvaluationAggregator 的输出，用于：
    - 预测准确率排行（方向评估）
    - Brier Score 排行（概率评价）
    - 区间覆盖率分析
    - MFE/MAE 路径分析
    """

    __tablename__ = "prediction_evaluations"

    evaluation_id: Mapped[str] = mapped_column(Text, primary_key=True)
    """ 评估唯一标识 """

    prediction_id: Mapped[str] = mapped_column(
        ForeignKey("predictions.prediction_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    """ 预测ID（外键） """

    evaluated_at: Mapped[dt] = mapped_column(nullable=False, index=True)
    """ 评估时刻 """

    # 方向评估
    direction_actual_label: Mapped[str] = mapped_column(Text, nullable=True)
    """ 实际方向标签：UP / DOWN / FLAT """

    direction_predicted: Mapped[str] = mapped_column(Text, nullable=True)
    """ 预测方向：LONG / SHORT / NEUTRAL """

    direction_is_correct: Mapped[bool] = mapped_column(default=False)
    """ 预测是否正确 """

    return_pct: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=True)
    """ 实际收益率（%） """

    # Brier Score
    brier_score: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=True)
    """ Brier Score（0-2 范围） """

    brier_is_valid: Mapped[bool] = mapped_column(default=False)
    """ Brier 计算是否有效（有完整的三分类概率） """

    # 区间覆盖
    interval_is_hit: Mapped[bool] = mapped_column(nullable=True)
    """ 终点价是否落入区间 """

    interval_width_pct: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=True)
    """ 区间宽度（占基准价%） """

    # MFE/MAE
    mfe_pct: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=True)
    """ 最大有利变动（%） """

    mae_pct: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=True)
    """ 最大不利变动（%） """

    # 价格误差
    price_error_mae: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=True)
    """ 点价预测的绝对误差 """

    price_error_mape: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=True)
    """ 平均绝对百分比误差（%） """

    # 有效性与失效原因
    is_valid: Mapped[bool] = mapped_column(default=True)
    """ 评估是否有效（若为 false，其他指标应忽略） """

    skip_reason: Mapped[str] = mapped_column(Text, nullable=True)
    """ 若被跳过的原因（如 SKIPPED_NO_BASE、SKIPPED_INSUFFICIENT_DATA） """

    # 元数据
    created_at: Mapped[dt]

    __table_args__ = (
        pk("pk_prediction_evaluations", "evaluation_id"),
        Index("idx_pred_eval_prediction", "prediction_id"),
        Index("idx_pred_eval_evaluated_at", "evaluated_at"),
        CheckConstraint(
            "direction_actual_label IS NULL OR direction_actual_label IN ('UP','DOWN','FLAT')",
            name="ck_pred_eval_actual_label",
        ),
        CheckConstraint(
            "direction_predicted IS NULL OR direction_predicted IN ('LONG','SHORT','NEUTRAL')",
            name="ck_pred_eval_predicted",
        ),
    )
