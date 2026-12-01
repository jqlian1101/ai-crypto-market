"""分析报告 → 预测登记的纯函数测试（PRD 30.9.2 / 4.7.3）。"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest

from aicrypto.domain.analysis.report import AnalysisReportContent, ScenarioProbability
from aicrypto.services.multi_agent_report import BIAS_NEUTRAL, BIAS_UNAVAILABLE
from aicrypto.services.prediction_registration import (
    BIAS_TO_DIRECTION,
    HorizonParseError,
    build_prediction_draft,
    parse_horizon,
    skip_reason,
)

PUBLISHED = dt.datetime(2026, 12, 1, 12, 0, tzinfo=None)


def _content(
    *,
    bias: str = "BULLISH",
    horizon: str = "4h",
    probs: ScenarioProbability | None = None,
) -> AnalysisReportContent:
    return AnalysisReportContent(
        summary="综合判断",
        market_bias=bias,
        time_horizon=horizon,
        scenario_probabilities=probs,
    )


class TestParseHorizon:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("4h", dt.timedelta(hours=4)),
            ("30m", dt.timedelta(minutes=30)),
            ("1d", dt.timedelta(days=1)),
            (" 2H ", dt.timedelta(hours=2)),
        ],
    )
    def test_valid(self, raw: str, expected: dt.timedelta) -> None:
        assert parse_horizon(raw) == expected

    @pytest.mark.parametrize("raw", ["", "4", "h4", "4w", "0h", "-1h", "abc"])
    def test_invalid_raises(self, raw: str) -> None:
        with pytest.raises(HorizonParseError):
            parse_horizon(raw)


class TestBiasMapping:
    def test_mapping_is_exactly_the_three_directions(self) -> None:
        assert BIAS_TO_DIRECTION == {
            "BULLISH": "UP",
            "BEARISH": "DOWN",
            BIAS_NEUTRAL: "NEUTRAL",
        }


class TestSkipReason:
    def test_conclusion_is_registered(self) -> None:
        assert skip_reason(_content(bias="BULLISH"), degraded_reason=None) is None

    def test_neutral_conclusion_is_registered(self) -> None:
        # NEUTRAL 是真实结论，必须可登记；不能与「没有结论」混为一谈
        assert skip_reason(_content(bias=BIAS_NEUTRAL), degraded_reason=None) is None

    def test_unavailable_is_never_registered(self) -> None:
        assert (
            skip_reason(_content(bias=BIAS_UNAVAILABLE), degraded_reason=None) == "NO_CONCLUSION"
        )

    def test_degraded_is_not_registered_even_with_conclusion(self) -> None:
        assert (
            skip_reason(_content(bias="BULLISH"), degraded_reason="LLM_TIMEOUT") == "DEGRADED"
        )

    def test_partial_result_is_not_registered(self) -> None:
        # 部分结果必然携带降级原因，且 market_bias 为 UNAVAILABLE
        content = _content(bias=BIAS_UNAVAILABLE)
        assert skip_reason(content, degraded_reason="LLM_TIMEOUT") == "DEGRADED"

    def test_normal_report_stored_as_partial_status_still_registers(self) -> None:
        # 正常完整分析在代码里以 PARTIAL 落库；判据不依赖 status，必须仍可登记
        assert skip_reason(_content(bias="BEARISH"), degraded_reason=None) is None


class TestBuildDraft:
    def test_probabilities_copied_as_decimal(self) -> None:
        probs = ScenarioProbability(up=0.5, down=0.3, flat=0.2)
        draft = build_prediction_draft(_content(probs=probs), published_at=PUBLISHED)
        assert draft.direction == "UP"
        assert draft.probability_up == Decimal("0.5")
        assert draft.probability_down == Decimal("0.3")
        assert draft.probability_flat == Decimal("0.2")

    def test_missing_probabilities_stay_none_not_zero(self) -> None:
        draft = build_prediction_draft(_content(probs=None), published_at=PUBLISHED)
        assert draft.probability_up is None
        assert draft.probability_down is None
        assert draft.probability_flat is None

    def test_window_and_expiry_from_horizon(self) -> None:
        draft = build_prediction_draft(_content(horizon="4h"), published_at=PUBLISHED)
        assert draft.prediction_window_start == PUBLISHED
        assert draft.prediction_window_end == PUBLISHED + dt.timedelta(hours=4)
        assert draft.expiry_at == draft.prediction_window_end

    def test_unavailable_input_is_refused(self) -> None:
        # 即使调用方绕过 skip_reason，也不能把 UNAVAILABLE 映射成方向
        with pytest.raises(ValueError):
            build_prediction_draft(_content(bias=BIAS_UNAVAILABLE), published_at=PUBLISHED)
