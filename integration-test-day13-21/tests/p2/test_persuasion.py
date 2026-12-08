"""[TC-P2-40..43] 人设与工时换算（第 18 天）。

契约（§7.4 Persuasion）：{text, persona, degraded, workHours}；
- 人设切换后文案语气应可区分（AC-D-06）；
- 设置时薪后 workHours ≈ price / hourlyRate；未设时薪时 workHours 为 null。
对应验收项：AC-D-06、TD-J-01/02/03。
"""

from __future__ import annotations

import pytest

from itlib.contract import ENDPOINTS
from itlib.factories import create_intent
from itlib.http import ApiClient

pytestmark = pytest.mark.p2


def _persuade(api: ApiClient, intent_id: str, persona: str | None = None):
    body = {"persona": persona} if persona else {}
    response = api.post(ENDPOINTS["intent_persuasion"].format(id=intent_id), json=body)
    if response.missing:
        pytest.skip("劝阻端点未实现（第 18 天交付）")
    assert response.status == 200, f"劝阻失败：{response.status} {response.text[:300]}"
    return response.json()


def _set_hourly_rate(api: ApiClient, cents: int | None):
    response = api.patch(ENDPOINTS["settings"], json={"hourlyRate": cents})
    if response.missing:
        pytest.skip("设置端点未实现（第 18 天交付）")
    assert response.status == 200, response.text[:300]


@pytest.mark.p2
def test_work_hours_null_without_hourly_rate(api: ApiClient, settings_sandbox, cleanup, unique):
    """[TC-P2-40] AC-D-06 未设时薪：workHours 必须为 null，且文案仍返回。"""
    _set_hourly_rate(api, None)
    intent = create_intent(api, cleanup, item_name=unique("IT-无时薪"), price=20000)
    body = _persuade(api, intent["id"])
    assert body.get("workHours") is None, f"未设时薪时 workHours 应为 null，实际 {body.get('workHours')!r}"
    assert body["text"].strip()


@pytest.mark.p2
def test_work_hours_follows_price_and_rate(api: ApiClient, settings_sandbox, cleanup, unique, data):
    """[TC-P2-41] AC-D-06 工时换算：workHours ≈ price / hourlyRate（容差 0.05h）。"""
    case = data.load("ai_cases.json")["workhour_cases"][0]
    _set_hourly_rate(api, case["hourlyRate"])
    intent = create_intent(api, cleanup, item_name=unique("IT-工时"), price=case["price"])
    body = _persuade(api, intent["id"])

    if body.get("workHours") is None:
        if body.get("degraded"):
            pytest.skip("AI 未配置，模板降级未返回工时（需后端在模板中保留 workHours）")
        pytest.fail("设置了时薪但 workHours 为 null（AC-D-06）")

    expected = case["price"] / case["hourlyRate"]
    assert abs(float(body["workHours"]) - expected) <= 0.05, (
        f"工时换算错误：workHours={body['workHours']}，期望≈{expected:.2f}"
    )


@pytest.mark.p2
def test_persona_changes_text(api: ApiClient, cleanup, unique):
    """[TC-P2-42] AC-D-06 人设区分：DIRECT 与 GENTLE 的文案必须不同（降级模板同样要区分）。"""
    intent = create_intent(api, cleanup, item_name=unique("IT-人设"), price=20000)
    direct = _persuade(api, intent["id"], "DIRECT")
    gentle = _persuade(api, intent["id"], "GENTLE")

    # 契约要求“语气显著区分”；模板降级不是相同文案的理由
    assert direct["text"].strip() and gentle["text"].strip(), "劝阻文案不得为空"
    assert direct["text"] != gentle["text"], "切换人设后文案完全相同，语气未区分（含降级模板）"


@pytest.mark.p2
def test_invalid_persona_rejected(api: ApiClient, cleanup, unique):
    """[TC-P2-43] AC-D-06 人设校验：非法 persona 必须 422。"""
    intent = create_intent(api, cleanup, item_name=unique("IT-非法人设"), price=1000)
    response = api.post(
        ENDPOINTS["intent_persuasion"].format(id=intent["id"]), json={"persona": "SARCASTIC"}
    )
    if response.missing:
        pytest.skip("劝阻端点未实现（第 18 天交付）")
    assert response.status == 422, f"非法人设应 422，实际 {response.status}：{response.text[:200]}"