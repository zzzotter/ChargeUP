"""[TC-P2-20..23] 冷静期默认值、延期与到期时间（第 16 天）。

断言全部相对“当前时间”，容差 5 分钟，避免时钟抖动导致偶发失败。
对应验收项：AC-D-03。
"""

from __future__ import annotations

from datetime import datetime

import pytest

from itlib.contract import COOLING_HOURS_DEFAULT, ENDPOINTS
from itlib.factories import create_intent, ensure_cooling, get_intent
from itlib.http import ApiClient
from itlib.validators import assert_iso8601, assert_time_close

pytestmark = pytest.mark.p2


@pytest.mark.p2
def test_cooling_default_is_48h(api: ApiClient, cleanup, unique):
    """[TC-P2-20] AC-D-03 默认冷静期：coolingEndsAt ≈ 当前时间 + 48h。"""
    intent = create_intent(api, cleanup, item_name=unique("IT-冷却48h"), price=1000)
    cooling = ensure_cooling(api, intent["id"])
    assert cooling["coolingEndsAt"], "进入冷却期后 coolingEndsAt 不得为空"
    assert_iso8601(cooling["coolingEndsAt"], "coolingEndsAt")
    assert_time_close(
        cooling["coolingEndsAt"],
        COOLING_HOURS_DEFAULT * 3600,
        tolerance_seconds=300,
        field="coolingEndsAt",
    )


@pytest.mark.p2
def test_cooling_end_is_stable(api: ApiClient, cleanup, unique):
    """[TC-P2-21] AC-D-03 时间稳定：重复读取 coolingEndsAt 不得漂移。"""
    intent = create_intent(api, cleanup, item_name=unique("IT-冷却稳定"), price=1000)
    cooling = ensure_cooling(api, intent["id"])
    first = cooling["coolingEndsAt"]
    second = get_intent(api, intent["id"])["coolingEndsAt"]
    assert first == second, f"coolingEndsAt 漂移：{first} -> {second}"


@pytest.mark.p2
def test_defer_extends_cooling(api: ApiClient, cleanup, unique):
    """[TC-P2-22] AC-D-03 延期：在原到期时间上顺延 48h（不是重置为 now+48h），且只允许一次。"""
    intent = create_intent(api, cleanup, item_name=unique("IT-延期延长"), price=1000)
    cooling = ensure_cooling(api, intent["id"])
    before = cooling["coolingEndsAt"]

    response = api.post(ENDPOINTS["intent_defer"].format(id=intent["id"]))
    if response.missing:
        pytest.skip("延期端点未实现（第 16 天交付）")
    assert response.status == 200, f"延期失败：{response.status} {response.text[:300]}"

    after = get_intent(api, intent["id"])["coolingEndsAt"]
    assert_iso8601(before, "coolingEndsAt(before)")
    assert_iso8601(after, "coolingEndsAt(after)")

    before_dt = datetime.fromisoformat(before.replace("Z", "+00:00"))
    after_dt = datetime.fromisoformat(after.replace("Z", "+00:00"))
    assert after_dt > before_dt, f"延期后到期时间未延后：{before} -> {after}"
    delta = (after_dt - before_dt).total_seconds()
    assert abs(delta - COOLING_HOURS_DEFAULT * 3600) <= 300, (
        f"延期应对原到期时间顺延 {COOLING_HOURS_DEFAULT}h，实际顺延 {delta / 3600:.2f}h：{before} -> {after}"
    )


@pytest.mark.p2
def test_decision_is_visible_in_list(api: ApiClient, cleanup, unique):
    """[TC-P2-23] AC-D-03 决策追溯：决策结果在详情与列表过滤中一致。"""
    intent = create_intent(api, cleanup, item_name=unique("IT-决策追溯"), price=1000)
    ensure_cooling(api, intent["id"])
    response = api.post(ENDPOINTS["intent_decision"].format(id=intent["id"]), json={"decision": "ABANDONED"})
    if response.missing:
        pytest.skip("决策端点未实现（第 16 天交付）")
    assert response.status == 200, response.text[:300]

    detail = get_intent(api, intent["id"])
    assert detail["status"] == "DECIDED"
    assert detail["decision"] == "ABANDONED"

    listing = api.get(ENDPOINTS["intent_list"], params={"status": "DECIDED", "pageSize": 100}).json()
    assert any(item["id"] == intent["id"] for item in listing["items"]), "已决策意图未出现在 DECIDED 列表"