"""分析报告 → 预测登记的纯函数部分（PRD 30.9.2 / 4.7.3）。

设计约束：

- **只登记有结论的报告**：``market_bias`` 为 ``UNAVAILABLE``、
  部分结果（``PARTIAL``）、或降级报告，一律**不登记**。
  没有结论就没有可被评估的预测；登记一个编出来的方向，
  会让评估口径把「模型没给结论」算成一次「对」或「错」。
- **不补默认值**：情景概率缺失时 ``probability_*`` 保持 ``None``，
  绝不写 0（0 会被读成「不可能」，与「未知」混淆）。
- **映射显式化**：报告的 ``market_bias`` 与预测表的 ``direction``
  取值集合不同，映射只在这里发生，其他地方不得各自再映射一次。
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.orm import Session

from aicrypto.domain.analysis.report import AnalysisReportContent
from aicrypto.domain.evaluation.evaluation_spec import EvaluationSkipReason
from aicrypto.infrastructure.logging import get_logger
from aicrypto.services.multi_agent_report import BIAS_NEUTRAL
from aicrypto.services.prediction_manager import PredictionManager
from aicrypto.services.reference_price import get_reference_price

logger = get_logger(__name__)

#: 报告 ``market_bias`` -> 预测 ``direction``（预测表只允许 UP / DOWN / NEUTRAL）。
BIAS_TO_DIRECTION: dict[str, str] = {
    "BULLISH": "UP",
    "BEARISH": "DOWN",
    BIAS_NEUTRAL: "NEUTRAL",
}

#: **只接受单个「数字 + 单位」**。区间（``4h-1d`` / ``24-48小时``）与模糊描述
#: （``数小时至1日``）刻意不匹配：两端都不确定时擅自挑一个端点，
#: 会把「模型没说清」变成一条有明确到期时刻的预测。
_HORIZON_RE = re.compile(r"^\s*(\d+)\s*(m|h|d|分钟|小时|日|天)\s*$", re.IGNORECASE)
_UNIT_SECONDS = {
    "m": 60,
    "h": 3600,
    "d": 86400,
    "分钟": 60,
    "小时": 3600,
    "日": 86400,
    "天": 86400,
}


class HorizonParseError(ValueError):
    """``time_horizon`` 无法解析为时长。"""


def parse_horizon(horizon: str) -> dt.timedelta:
    """``'4h'`` / ``'30m'`` / ``'1d'`` / ``'24小时'`` / ``'1日'`` / ``'30分钟'`` -> ``timedelta``。

    无法解析（含区间、模糊描述、超大时长）一律抛 :class:`HorizonParseError`。
    """
    match = _HORIZON_RE.match(horizon or "")
    if match is None:
        raise HorizonParseError(f"无法解析 time_horizon: {horizon!r}")
    try:
        amount = int(match.group(1))
    except ValueError as exc:  # 超长数字串会触发 int 的位数上限
        raise HorizonParseError(f"time_horizon 数值过大: {horizon!r}") from exc
    if amount <= 0:
        raise HorizonParseError(f"time_horizon 必须为正: {horizon!r}")
    try:
        return dt.timedelta(seconds=amount * _UNIT_SECONDS[match.group(2).lower()])
    except OverflowError as exc:
        raise HorizonParseError(f"time_horizon 超出可表示范围: {horizon!r}") from exc


def _window_end(published_at: dt.datetime, horizon: str) -> dt.datetime:
    """``published_at + horizon``；日期加法溢出同样视为 horizon 不可用。"""
    try:
        return published_at + parse_horizon(horizon)
    except OverflowError as exc:
        raise HorizonParseError(f"time_horizon 超出可表示范围: {horizon!r}") from exc


@dataclass(frozen=True, slots=True)
class PredictionDraft:
    """待登记预测的字段（尚未落库）。"""

    direction: str
    probability_up: Decimal | None
    probability_down: Decimal | None
    probability_flat: Decimal | None
    prediction_window_start: dt.datetime
    prediction_window_end: dt.datetime
    expiry_at: dt.datetime


def canonical_bias(raw: str) -> str:
    """把 ``market_bias`` 归一为映射键：仅去首尾空白、统一大小写。

    **不做任何语义猜测**：``NEUTRAL_BEARISH``、``偏空`` 这类混合/中文表述
    归一后仍不在 :data:`BIAS_TO_DIRECTION` 里，按「没有结论」处理。
    """
    return (raw or "").strip().upper()


def skip_reason(
    content: AnalysisReportContent,
    *,
    degraded_reason: str | None,
) -> str | None:
    """返回不登记的原因；``None`` 表示应当登记。

    **判据刻意不用 ``run.status``**：当前代码里正常的完整分析也以
    ``PARTIAL`` 落库（见 ``tests/unit/test_anomaly_revision.py`` 的说明），
    ``status`` 已无法区分「完整」与「部分」。真正可靠的信号是
    ``degraded_reason`` 与 ``market_bias``——部分结果必然携带
    降级原因，且 ``market_bias`` 为 ``UNAVAILABLE``。
    """
    if degraded_reason:
        return "DEGRADED"
    if canonical_bias(content.market_bias) not in BIAS_TO_DIRECTION:
        return "NO_CONCLUSION"
    return None


def build_prediction_draft(
    content: AnalysisReportContent,
    *,
    published_at: dt.datetime,
) -> PredictionDraft:
    """从一份**有结论**的报告构造预测草稿。

    调用前须先用 :func:`skip_reason` 过滤；这里对无结论输入直接报错，
    防止有人绕过过滤把 ``UNAVAILABLE`` 映射成别的东西。
    """
    direction = BIAS_TO_DIRECTION.get(canonical_bias(content.market_bias))
    if direction is None:
        raise ValueError(f"market_bias={content.market_bias!r} 无法登记为预测")

    probs = content.scenario_probabilities
    if probs is not None:
        p_up: Decimal | None = Decimal(str(probs.up))
        p_down: Decimal | None = Decimal(str(probs.down))
        p_flat: Decimal | None = Decimal(str(probs.flat))
    else:
        p_up = p_down = p_flat = None

    window_end = _window_end(published_at, content.time_horizon)
    return PredictionDraft(
        direction=direction,
        probability_up=p_up,
        probability_down=p_down,
        probability_flat=p_flat,
        prediction_window_start=published_at,
        prediction_window_end=window_end,
        expiry_at=window_end,
    )


def register_from_report(
    db: Session,
    *,
    analysis_run_id: str,
    symbol: str,
    market_type: str,
    content: AnalysisReportContent,
    degraded_reason: str | None,
    published_at: dt.datetime,
) -> str | None:
    """从已发布报告登记一条预测。

    返回新预测的 ``prediction_id``；按规则跳过时返回 ``None``（并记日志）。

    **调用方须与报告写入处于同一事务**：登记失败应使整个发布回滚，
    避免「报告已发布、预测缺失」的半成品。

    **唯一例外是 horizon 内容格式错误**：``time_horizon`` 是模型产出，
    解析不了（区间、模糊描述、超大时长）时记 ``INVALID_HORIZON`` 并跳过，
    **不**让整份报告回滚。只捕获 :class:`HorizonParseError`——
    数据库故障等其余异常必须照常传播，触发同事务回滚。

    **基准价 P0（PRD 33.2）**：按 ``published_at`` 冻结发布前 ≤5 秒内已接收的
    最新成交价（与信号登记共用 :func:`get_reference_price`）。取不到时不伪造
    价格、也不回滚合法报告：预测照常登记（保留样本可追溯性），但标记
    ``evaluation_status=SKIPPED`` 与 ``SKIPPED_NO_BASE``，评估器不会把它算进
    指标分母。
    """
    reason = skip_reason(content, degraded_reason=degraded_reason)
    if reason is not None:
        logger.info(
            "prediction_skipped",
            analysis_run_id=analysis_run_id,
            symbol=symbol,
            reason=reason,
        )
        return None

    try:
        draft = build_prediction_draft(content, published_at=published_at)
    except HorizonParseError as exc:
        logger.warning(
            "prediction_skipped",
            analysis_run_id=analysis_run_id,
            symbol=symbol,
            reason="INVALID_HORIZON",
            time_horizon=content.time_horizon,
            error=str(exc),
        )
        return None

    base = get_reference_price(
        db, symbol=symbol, market_type=market_type, published_at=published_at
    )
    prediction = PredictionManager.register_prediction(
        db,
        analysis_run_id=analysis_run_id,
        symbol=symbol,
        market_type=market_type,
        direction=draft.direction,
        probability_up=draft.probability_up,
        probability_down=draft.probability_down,
        probability_flat=draft.probability_flat,
        prediction_window_start=draft.prediction_window_start,
        prediction_window_end=draft.prediction_window_end,
        expiry_at=draft.expiry_at,
        published_at=published_at,
        reference_price=base.price if base is not None else None,
        reference_price_at=base.at if base is not None else None,
    )
    if base is None:
        prediction.evaluation_status = "SKIPPED"
        prediction.evaluation_skip_reason = EvaluationSkipReason.NO_REFERENCE_PRICE.value
        logger.warning(
            "prediction_registered_without_reference_price",
            analysis_run_id=analysis_run_id,
            prediction_id=prediction.prediction_id,
            symbol=symbol,
            market_type=market_type,
            published_at=published_at,
            reason=EvaluationSkipReason.NO_REFERENCE_PRICE.value,
        )
    return prediction.prediction_id


__all__ = [
    "BIAS_TO_DIRECTION",
    "HorizonParseError",
    "PredictionDraft",
    "build_prediction_draft",
    "canonical_bias",
    "parse_horizon",
    "register_from_report",
    "skip_reason",
]
