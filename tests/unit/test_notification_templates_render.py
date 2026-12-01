"""消息模板渲染（第二步）单元测试：不依赖数据库。"""

from datetime import datetime
from types import SimpleNamespace

import pytest

from aicrypto.domain.anomaly.revision import RevisionBody
from aicrypto.infrastructure.notifications.render import render_anomaly_card
from aicrypto.infrastructure.notifications.templates import render_body


def _event(revision: int = 0):
    return SimpleNamespace(
        symbol="BTCUSDT",
        revision=revision,
        severity="WARN",
        rule_id="PRICE_CRIT",
        rule_version="v1",
        direction="UP",
        window_start=datetime(2026, 12, 1, 9, 0),
        window_end=datetime(2026, 12, 1, 9, 5),
        detected_at=datetime(2026, 12, 1, 9, 5, 30),
        revision_reason=None,
    )


def _title(card: dict) -> str:
    return card["card"]["header"]["title"]["content"]


def test_render_body_substitutes_placeholders():
    assert render_body("$symbol 异动（$severity）", {"symbol": "BTCUSDT", "severity": "WARN"}) == (
        "BTCUSDT 异动（WARN）"
    )


def test_render_body_missing_variable_raises():
    with pytest.raises(KeyError):
        render_body("$symbol $unknown", {"symbol": "BTCUSDT"})


def test_no_template_keeps_builtin_title():
    card = render_anomaly_card(_event(), body=RevisionBody.NONE, title_template=None)
    assert _title(card) == "BTCUSDT 异动快报"


def test_template_overrides_title():
    card = render_anomaly_card(
        _event(),
        body=RevisionBody.NONE,
        title_template="[$severity] $symbol 异动",
    )
    assert _title(card) == "[WARN] BTCUSDT 异动"


def test_template_with_missing_variable_falls_back_to_builtin_title():
    card = render_anomaly_card(
        _event(),
        body=RevisionBody.NONE,
        title_template="$symbol $nope",
    )
    assert _title(card) == "BTCUSDT 异动快报"


def test_revision_title_still_uses_builtin_when_template_absent():
    card = render_anomaly_card(_event(revision=1), body=RevisionBody.NONE, title_template=None)
    assert _title(card) == "BTCUSDT 异动快报（AI 解读已更新）"


def _body_content(card: dict, index: int = 0) -> str:
    return card["card"]["elements"][index]["text"]["content"]


def test_body_template_renders_event_fields():
    card = render_anomaly_card(
        _event(),
        body=RevisionBody.NONE,
        body_template="规则 $rule_id@$rule_version 方向 $direction 窗口 $window_start",
    )
    assert _body_content(card) == "规则 PRICE_CRIT@v1 方向 UP 窗口 2026-12-01 09:00"


def test_body_template_missing_variable_falls_back_to_builtin_body():
    card = render_anomaly_card(
        _event(),
        body=RevisionBody.NONE,
        body_template="$rule_id $not_a_field",
    )
    assert "**规则**：PRICE_CRIT（v1）" in _body_content(card)


def test_interpretation_template_renders_on_full():
    interp = {
        "summary": "摘要文本",
        "market_bias": "偏多",
        "scenario_probabilities": {"up": 0.5, "down": 0.3, "flat": 0.2},
        "dominant_factors": ["资金流入", "OI 上升"],
        "invalidation_conditions": ["跌破 100"],
    }
    card = render_anomaly_card(
        _event(revision=1),
        body=RevisionBody.FULL,
        interpretation=interp,
        interpretation_template="$summary | $market_bias | 上行 $prob_up",
    )
    assert _body_content(card, 1) == "摘要文本 | 偏多 | 上行 50%"


def test_interpretation_template_ignored_on_brief():
    # 降级时即使模板无占位符，也必须使用代码文案，不能输出"已解读"内容。
    card = render_anomaly_card(
        _event(revision=1),
        body=RevisionBody.BRIEF,
        interpretation={"degraded_reason": "报告未发布"},
        interpretation_template="固定文案不含占位符",
    )
    content = _body_content(card, 1)
    assert "分析降级（报告未发布）" in content
    assert "固定文案" not in content


def test_interpretation_template_missing_variable_falls_back():
    interp = {"summary": "x", "scenario_probabilities": {"up": 0.5, "down": 0.3, "flat": 0.2}}
    card = render_anomaly_card(
        _event(revision=1),
        body=RevisionBody.FULL,
        interpretation=interp,
        interpretation_template="$summary $nope",
    )
    assert "**情景概率**" in _body_content(card, 1)
