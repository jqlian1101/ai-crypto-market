"""
信号注册与管理服务

职责：
1. 从异动规则/其他来源注册信号 → signals 表
2. 冻结基准价 P0（评估时刻的最新成交价，新鲜度 ≤5s）
3. 追踪与预测的关联关系
"""

from datetime import datetime as dt
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import and_, desc, select
from sqlalchemy.orm import Session

from aicrypto.common.clock import now as clock_now
from aicrypto.domain.evaluation.evaluation_spec import (
    REFERENCE_PRICE_MAX_STALENESS_SECONDS,
)
from aicrypto.infrastructure.database.models.evaluation import Signal
from aicrypto.infrastructure.database.models.market import MarketTrade
from aicrypto.infrastructure.logging import get_logger

logger = get_logger(__name__)


class SignalManager:
    """信号注册与管理"""

    @staticmethod
    def register_signal(
        db: Session,
        snapshot_id: str,
        rule_id: str,
        symbol: str,
        market_type: str,
        direction: str,
        confidence: Decimal | None = None,
        scenario_probabilities: dict | None = None,
        price_target: Decimal | None = None,
        price_interval_lower: Decimal | None = None,
        price_interval_upper: Decimal | None = None,
        signal_window_start: dt | None = None,
        signal_window_end: dt | None = None,
        prediction_window_start: dt | None = None,
        prediction_window_end: dt | None = None,
        published_at: dt | None = None,
    ) -> Signal:
        """
        注册信号并冻结基准价 P0

        PRD 33.2：
        - P0 = 发布时已接收的最新有效成交价
        - 新鲜度：交易时刻与本地接收时刻均不晚于 published_at，距离不超 5 秒
        - 一旦落库不可变

        Args:
            db: 数据库会话
            snapshot_id: 市场快照ID
            rule_id: 触发规则ID
            symbol: 交易对
            market_type: 市场类型
            direction: 信号方向（UP/DOWN/FLAT/NEUTRAL）
            confidence: 置信度
            scenario_probabilities: 情景概率分布
            price_target: 点价预测
            price_interval_lower/upper: 区间预测
            signal_window_start: 分析窗口开始
            signal_window_end: 分析窗口结束
            prediction_window_start: 预测窗口开始
            prediction_window_end: 预测窗口结束
            published_at: 发布时刻（评估基准时刻）

        Returns:
            创建的 Signal 对象

        Raises:
            ValueError: 无法获取有效基准价时
        """
        if published_at is None:
            published_at = clock_now()

        # 获取基准价 P0：已接收的最新成交价，新鲜度 ≤5s
        reference_price_data = SignalManager._get_reference_price(
            db, symbol, market_type, published_at
        )

        if not reference_price_data:
            raise ValueError(f"Cannot get reference price for {symbol} at {published_at}")

        reference_price, reference_price_at, reference_price_source = reference_price_data

        # 检验新鲜度
        staleness = (published_at - reference_price_at).total_seconds()
        if staleness > REFERENCE_PRICE_MAX_STALENESS_SECONDS:
            logger.warning(
                f"Reference price staleness exceeds {REFERENCE_PRICE_MAX_STALENESS_SECONDS}s",
                extra={
                    "symbol": symbol,
                    "staleness_seconds": staleness,
                    "reference_price_at": reference_price_at,
                    "published_at": published_at,
                },
            )

        # 生成信号ID
        signal_id = f"sig_{uuid4().hex[:16]}"

        # 创建信号记录
        signal = Signal(
            signal_id=signal_id,
            snapshot_id=snapshot_id,
            rule_id=rule_id,
            published_at=published_at,
            signal_window_start=signal_window_start or clock_now(),
            signal_window_end=signal_window_end or clock_now(),
            prediction_window_start=prediction_window_start or clock_now(),
            prediction_window_end=prediction_window_end or clock_now(),
            symbol=symbol,
            market_type=market_type,
            reference_price=reference_price,
            reference_price_at=reference_price_at,
            reference_price_source=reference_price_source,
            direction=direction,
            confidence=confidence,
            scenario_probabilities=scenario_probabilities,
            price_target=price_target,
            price_interval_lower=price_interval_lower,
            price_interval_upper=price_interval_upper,
            # 模型上为 NOT NULL 且无默认值，必须显式写入
            created_at=clock_now(),
            updated_at=clock_now(),
        )

        db.add(signal)
        db.flush()

        logger.info(
            f"Registered signal {signal_id}",
            extra={
                "signal_id": signal_id,
                "rule_id": rule_id,
                "symbol": symbol,
                "direction": direction,
                "reference_price": float(reference_price),
                "reference_price_at": reference_price_at,
            },
        )

        return signal

    @staticmethod
    def _get_reference_price(
        db: Session,
        symbol: str,
        market_type: str,
        published_at: dt,
    ) -> tuple[Decimal, dt, str] | None:
        """
        获取基准价 P0（已接收的最新成交价）

        搜索范围：published_at 之前 ≤5 秒内的成交

        Returns:
            (价格, 成交时刻, 来源) 或 None
        """
        # 搜索最近 5 秒内的成交
        window_start = published_at - timedelta(seconds=REFERENCE_PRICE_MAX_STALENESS_SECONDS)

        stmt = (
            select(MarketTrade)
            .where(
                and_(
                    MarketTrade.symbol == symbol,
                    MarketTrade.market_type == market_type,
                    MarketTrade.received_at <= published_at,
                    MarketTrade.received_at >= window_start,
                )
            )
            .order_by(desc(MarketTrade.received_at))
            .limit(1)
        )

        result = db.execute(stmt)
        trade = result.scalar_one_or_none()

        if trade:
            return (trade.price, trade.received_at, "market_trades")

        return None
