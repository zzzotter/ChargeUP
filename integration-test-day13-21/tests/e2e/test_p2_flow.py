"""[TC-E2E-20] 第 20 天 P2 主路径：意图 → 相似 → 劝阻 → 冷静期 → 延期 → 决策。

对应验收项：AC-D-01、AC-D-02、AC-D-03、AC-F-09。
"""

from __future__ import annotations

import pytest

from itlib.contract import ENDPOINTS
from itlib.factories import create_intent, create_wardrobe, ensure_cooling, get_intent
from itlib.http import ApiClient

pytestmark = pytest.mark.e2e


@pytest.mark.e2e
def test_p2_main_flow(api: ApiClient, cleanup, unique):
    """[TC-E2E-20] AC-D-01/02/03 P2 主路径：各环节串起来可用且状态一致。"""
    wardrobe = create_wardrobe(api, cleanup, name=unique("IT-E2E-AF1-白"), price=79900)
    intent = create_intent(api, cleanup, item_name=unique("IT-E2E-AF1-黑"), price=79900)
    intent_id = intent["id"]
    assert intent["status"] == "CREATED"

    similar = api.post(ENDPOINTS["intent_similar"].format(id=intent_id))
    if similar.missing:
        pytest.skip("相似检测端点未实现（第 17 天交付）")
    assert similar.status == 200, similar.text[:300]
    assert isinstance(similar.json(), list)

    persuasion = api.post(ENDPOINTS["intent_persuasion"].format(id=intent_id), json={"persona": "GENTLE"})
    if persuasion.missing:
        pytest.skip("劝阻端点未实现（第 18 天交付）")
    assert persuasion.status == 200, persuasion.text[:300]
    assert persuasion.json()["text"].strip()

    cooling = ensure_cooling(api, intent_id)
    assert cooling["status"] == "COOLING_DOWN"

    defer = api.post(ENDPOINTS["intent_defer"].format(id=intent_id))
    if not defer.missing:
        assert defer.status == 200, defer.text[:300]

    decision = api.post(ENDPOINTS["intent_decision"].format(id=intent_id), json={"decision": "ABANDONED"})
    if decision.missing:
        pytest.skip("决策端点未实现（第 16 天交付）")
    assert decision.status == 200, decision.text[:300]

    final = get_intent(api, intent_id)
    assert final["status"] == "DECIDED"
    assert final["decision"] == "ABANDONED"