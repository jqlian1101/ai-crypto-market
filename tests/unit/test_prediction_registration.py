"""分析报告 → 预测登记的纯函数测试（PRD 30.9.2 / 4.7.3）。"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest

from aicrypto.domain.analysis.report import AnalysisReportContent, ScenarioProbability
from aicrypto.services.multi_agent_report import BIAS_NEUTRAL, BIAS_UNAVAILABLE
from aicrypto.services.prediction_manager import PredictionManager
from aicrypto.services.prediction_registration import (
    BIAS_TO_DIRECTION,
    HorizonParseError,
    build_prediction_draft,
    canonical_bias,
    parse_horizon,
    register_from_report,
    skip_reason,
)
from aicrypto.services.reference_price import ReferencePrice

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
            ("24小时", dt.timedelta(hours=24)),
            ("1日", dt.timedelta(days=1)),
            ("30分钟", dt.timedelta(minutes=30)),
            ("2天", dt.timedelta(days=2)),
        ],
    )
    def test_valid(self, raw: str, expected: dt.timedelta) -> None:
        assert parse_horizon(raw) == expected

    @pytest.mark.parametrize(
        "raw",
        [
            "",
            "4",
            "h4",
            "4w",
            "0h",
            "-1h",
            "abc",
            # 区间与模糊描述：不擅自挑端点
            "4h-1d",
            "24-48小时",
            "数小时至1日",
            "4h, 1d",
        ],
    )
    def test_invalid_raises(self, raw: str) -> None:
        with pytest.raises(HorizonParseError):
            parse_horizon(raw)

    @pytest.mark.parametrize("raw", ["999999999999999999999999999999d", "1" * 5000 + "h"])
    def test_overflow_is_horizon_error(self, raw: str) -> None:
        with pytest.raises(HorizonParseError):
            parse_horizon(raw)


class TestBiasMapping:
    def test_mapping_is_exactly_the_three_directions(self) -> None:
        assert BIAS_TO_DIRECTION == {
            "BULLISH": "UP",
            "BEARISH": "DOWN",
            BIAS_NEUTRAL: "NEUTRAL",
        }

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("bullish", "BULLISH"),
            ("  Bearish ", "BEARISH"),
            ("neutral", BIAS_NEUTRAL),
        ],
    )
    def test_canonical_bias_normalizes_case_and_whitespace(self, raw: str, expected: str) -> None:
        assert canonical_bias(raw) == expected

    @pytest.mark.parametrize("raw", ["NEUTRAL_BEARISH", "偏空", "偏多", ""])
    def test_canonical_bias_does_not_guess(self, raw: str) -> None:
        assert canonical_bias(raw) not in BIAS_TO_DIRECTION


class TestSkipReason:
    def test_conclusion_is_registered(self) -> None:
        assert skip_reason(_content(bias="BULLISH"), degraded_reason=None) is None

    def test_neutral_conclusion_is_registered(self) -> None:
        # NEUTRAL 是真实结论，必须可登记；不能与「没有结论」混为一谈
        assert skip_reason(_content(bias=BIAS_NEUTRAL), degraded_reason=None) is None

    def test_unavailable_is_never_registered(self) -> None:
        assert skip_reason(_content(bias=BIAS_UNAVAILABLE), degraded_reason=None) == "NO_CONCLUSION"

    def test_degraded_is_not_registered_even_with_conclusion(self) -> None:
        assert skip_reason(_content(bias="BULLISH"), degraded_reason="LLM_TIMEOUT") == "DEGRADED"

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

    def test_date_addition_overflow_is_horizon_error(self) -> None:
        # 模型给的超长 horizon 让日期加法溢出时，必须转成 HorizonParseError
        with pytest.raises(HorizonParseError):
            build_prediction_draft(_content(horizon="999999d"), published_at=dt.datetime.max)


class TestRegisterFromReport:
    def _register(
        self,
        monkeypatch: pytest.MonkeyPatch,
        content: AnalysisReportContent,
        *,
        degraded_reason: str | None = None,
        base: ReferencePrice | None = ReferencePrice(
            price=Decimal("42000.5"), at=PUBLISHED, source="market_trades"
        ),
        price_error: Exception | None = None,
    ) -> tuple[str | None, list[dict[str, object]], list[object]]:
        calls: list[dict[str, object]] = []
        registered: list[object] = []

        def fake_register(db: object, **kwargs: object) -> object:
            calls.append(kwargs)
            prediction = type(
                "Prediction",
                (),
                {
                    "prediction_id": "pred-1",
                    "evaluation_status": "PENDING",
                    "evaluation_skip_reason": None,
                },
            )()
            registered.append(prediction)
            return prediction

        def fake_reference_price(db: object, **kwargs: object) -> ReferencePrice | None:
            if price_error is not None:
                raise price_error
            return base

        monkeypatch.setattr(PredictionManager, "register_prediction", staticmethod(fake_register))
        monkeypatch.setattr(
            "aicrypto.services.prediction_registration.get_reference_price",
            fake_reference_price,
        )
        result = register_from_report(
            object(),  # type: ignore[arg-type]  # fake 不碰 db
            analysis_run_id="run-1",
            symbol="BTC/USDT",
            market_type="SPOT",
            content=content,
            degraded_reason=degraded_reason,
            published_at=PUBLISHED,
        )
        return result, calls, registered

    def test_invalid_horizon_skips_without_calling_manager(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        result, calls, _ = self._register(monkeypatch, _content(horizon="24-48小时"))
        assert result is None
        assert calls == []

    def test_fuzzy_horizon_skips_without_calling_manager(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        result, calls, _ = self._register(monkeypatch, _content(horizon="数小时至1日"))
        assert result is None
        assert calls == []

    def test_valid_horizon_registers_with_expected_arguments(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        probs = ScenarioProbability(up=0.5, down=0.3, flat=0.2)
        result, calls, _ = self._register(
            monkeypatch, _content(bias="bearish", horizon="24小时", probs=probs)
        )
        assert result == "pred-1"
        assert len(calls) == 1
        kwargs = calls[0]
        assert kwargs["direction"] == "DOWN"
        assert kwargs["probability_up"] == Decimal("0.5")
        assert kwargs["prediction_window_start"] == PUBLISHED
        assert kwargs["prediction_window_end"] == PUBLISHED + dt.timedelta(hours=24)
        assert kwargs["expiry_at"] == kwargs["prediction_window_end"]

    def test_published_at_is_passed_through(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # 发布时刻必须显式传给 manager，不能让它退回 run.finished_at / now
        _, calls, _ = self._register(monkeypatch, _content())
        assert calls[0]["published_at"] == PUBLISHED

    def test_reference_price_is_frozen_from_shared_helper(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        base = ReferencePrice(
            price=Decimal("42000.5"),
            at=PUBLISHED - dt.timedelta(seconds=2),
            source="market_trades",
        )
        _, calls, registered = self._register(monkeypatch, _content(), base=base)
        assert calls[0]["reference_price"] == Decimal("42000.5")
        assert calls[0]["reference_price_at"] == PUBLISHED - dt.timedelta(seconds=2)
        assert registered[0].evaluation_status == "PENDING"
        assert registered[0].evaluation_skip_reason is None

    def test_missing_reference_price_marks_skipped_without_faking_price(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # 缺基准价：不回滚报告、不伪造价格，但显式标记 SKIPPED_NO_BASE
        result, calls, registered = self._register(monkeypatch, _content(), base=None)
        assert result == "pred-1"
        assert calls[0]["reference_price"] is None
        assert calls[0]["reference_price_at"] is None
        assert registered[0].evaluation_status == "SKIPPED"
        assert registered[0].evaluation_skip_reason == "SKIPPED_NO_BASE"

    def test_reference_price_lookup_database_error_propagates(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # 取价查询的数据库故障不能被吞成「没有基准价」
        with pytest.raises(RuntimeError, match="db down"):
            self._register(monkeypatch, _content(), price_error=RuntimeError("db down"))

    def test_database_error_still_propagates(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # 只吞 horizon 格式错误；DB 故障必须照常抛出，让同事务回滚
        def boom(db: object, **kwargs: object) -> object:
            raise RuntimeError("db down")

        monkeypatch.setattr(PredictionManager, "register_prediction", staticmethod(boom))
        monkeypatch.setattr(
            "aicrypto.services.prediction_registration.get_reference_price",
            lambda db, **kwargs: ReferencePrice(
                price=Decimal("1"), at=PUBLISHED, source="market_trades"
            ),
        )
        with pytest.raises(RuntimeError, match="db down"):
            register_from_report(
                object(),  # type: ignore[arg-type]
                analysis_run_id="run-1",
                symbol="BTC/USDT",
                market_type="SPOT",
                content=_content(horizon="4h"),
                degraded_reason=None,
                published_at=PUBLISHED,
            )
