"""[TC-P2-10..15] 状态机合法/非法流转（第 15–16 天）。

契约（§7.3 + §7.2）：
- 外部状态：CREATED · COOLING_DOWN · DECIDED
- 决策：BOUGHT / ABANDONED / DEFERRED
- 状态机不可逆（延期除外）；非法流转 409 INVALID_STATE_TRANSITION；延期仅一次
对应验收项：AC-D-03。
"""

from __future__ import annotations

import pytest

from itlib.contract import ENDPOINTS
from itlib.factories import create_intent, ensure_cooling, get_intent
from itlib.http import ApiClient

pytestmark = pytest.mark.p2


def _decide(api: ApiClient, intent_id: str, decision: str):
    return api.post(ENDPOINTS["intent_decision"].format(id=intent_id), json={"decision": decision})


def _defer(api: ApiClient, intent_id: str):
    return api.post(ENDPOINTS["intent_defer"].format(id=intent_id))


@pytest.mark.p2
def test_decision_before_cooling_is_rejected(api: ApiClient, cleanup, unique):
    """[TC-P2-10] AC-D-03 非法流转：CREATED 直接决策必须 409。"""
    intent = create_intent(api, cleanup, item_name=unique("IT-提前决策"), price=1000)
    assert intent["status"] == "CREATED"
    response = _decide(api, intent["id"], "BOUGHT")
    if response.missing:
        pytest.skip("决策端点未实现（第 16 天交付）")
    assert response.status == 409, f"CREATED 直接决策应 409，实际 {response.status}：{response.text[:200]}"
    assert response.json()["code"] == "INVALID_STATE_TRANSITION"
    assert get_intent(api, intent["id"])["status"] == "CREATED", "非法流转不应改变状态"


@pytest.mark.p2
def test_defer_before_cooling_is_rejected(api: ApiClient, cleanup, unique):
    """[TC-P2-11] AC-D-03 非法流转：仅 COOLING_DOWN 可延期，CREATED 延期必须 409。"""
    intent = create_intent(api, cleanup, item_name=unique("IT-提前延期"), price=1000)
    response = _defer(api, intent["id"])
    if response.missing:
        pytest.skip("延期端点未实现（第 16 天交付）")
    assert response.status == 409, f"CREATED 延期应 409，实际 {response.status}"


@pytest.mark.p2
def test_defer_once_keeps_cooling(api: ApiClient, cleanup, unique):
    """[TC-P2-12] AC-D-03 延期：成功后仍为 COOLING_DOWN，deferredOnce=true。"""
    intent = create_intent(api, cleanup, item_name=unique("IT-延期"), price=1000)
    cooling = ensure_cooling(api, intent["id"])
    assert cooling["status"] == "COOLING_DOWN"

    response = _defer(api, intent["id"])
    if response.missing:
        pytest.skip("延期端点未实现（第 16 天交付）")
    assert response.status == 200, f"首次延期应 200，实际 {response.status}：{response.text[:300]}"

    after = get_intent(api, intent["id"])
    assert after["status"] == "COOLING_DOWN", "延期不应离开冷静期"
    assert after["deferredOnce"] is True


@pytest.mark.p2
def test_second_defer_is_rejected(api: ApiClient, cleanup, unique):
    """[TC-P2-13] AC-D-03 延期仅一次：二次延期必须 409。"""
    intent = create_intent(api, cleanup, item_name=unique("IT-二次延期"), price=1000)
    ensure_cooling(api, intent["id"])
    first = _defer(api, intent["id"])
    if first.missing:
        pytest.skip("延期端点未实现（第 16 天交付）")
    assert first.status == 200

    second = _defer(api, intent["id"])
    assert second.status == 409, f"二次延期应 409，实际 {second.status}"


@pytest.mark.p2
def test_decision_after_cooling_is_irreversible(api: ApiClient, cleanup, unique):
    """[TC-P2-14] AC-D-03 不可逆：决策后状态为 DECIDED，再次决策必须 409。"""
    intent = create_intent(api, cleanup, item_name=unique("IT-决策"), price=1000)
    ensure_cooling(api, intent["id"])

    decided = _decide(api, intent["id"], "BOUGHT")
    if decided.missing:
        pytest.skip("决策端点未实现（第 16 天交付）")
    assert decided.status == 200, f"冷却期决策应 200，实际 {decided.status}：{decided.text[:300]}"

    body = get_intent(api, intent["id"])
    assert body["status"] == "DECIDED"
    assert body["decision"] == "BOUGHT"

    again = _decide(api, intent["id"], "ABANDONED")
    assert again.status == 409, f"已决策后再决策应 409，实际 {again.status}"
    assert get_intent(api, intent["id"])["decision"] == "BOUGHT", "不可逆性被破坏"


@pytest.mark.p2
@pytest.mark.parametrize("decision", ["BOUGHT", "ABANDONED"])
def test_all_allowed_decisions(api: ApiClient, cleanup, unique, decision):
    """[TC-P2-15] AC-D-03 合法决策：BOUGHT / ABANDONED 均可落库。"""
    intent = create_intent(api, cleanup, item_name=unique(f"IT-决策-{decision}"), price=1000)
    ensure_cooling(api, intent["id"])
    response = _decide(api, intent["id"], decision)
    if response.missing:
        pytest.skip("决策端点未实现（第 16 天交付）")
    assert response.status == 200, response.text[:300]
    assert get_intent(api, intent["id"])["decision"] == decision