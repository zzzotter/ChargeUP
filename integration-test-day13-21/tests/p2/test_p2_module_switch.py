"""[TC-P2-60..62] P2 模块整体禁用开关（AC-D-07）。

禁用后：P2 接口 409 MODULE_DISABLED，P0/P1 不受影响。
"""

from __future__ import annotations

import pytest

from itlib.contract import ENDPOINTS
from itlib.http import ApiClient

pytestmark = pytest.mark.p2


def _set_module(api: ApiClient, module: str, enabled: bool):
    response = api.patch(ENDPOINTS["settings"], json={"modules": {module: enabled}})
    if response.missing:
        pytest.skip("设置端点未实现（第 18 天交付）")
    assert response.status == 200, response.text[:300]
    return response.json()


@pytest.mark.p2
def test_disable_intents_blocks_p2(api: ApiClient, settings_sandbox):
    """[TC-P2-60] AC-D-07 关闭 P2：意图列表与创建均返回 409 MODULE_DISABLED。"""
    _set_module(api, "intents", False)

    listing = api.get(ENDPOINTS["intent_list"])
    if listing.missing:
        pytest.skip("购买意图端点未实现（第 15 天交付），无法验证禁用效果")
    assert listing.status == 409, f"关闭 P2 后列表应 409，实际 {listing.status}"
    assert listing.json()["code"] == "MODULE_DISABLED"

    create = api.post(ENDPOINTS["intent_create"], json={"itemName": "IT-关闭后意图", "price": 100})
    assert create.status == 409, f"关闭 P2 后创建应 409，实际 {create.status}"


@pytest.mark.p2
def test_disable_intents_keeps_p0_and_p1(api: ApiClient, settings_sandbox):
    """[TC-P2-61] AC-D-07 关闭 P2 不影响 P0/P1。"""
    _set_module(api, "intents", False)
    for path in ("/transactions", "/stats/summary", "/budget"):
        assert api.get(path).status == 200, f"关闭 P2 后 P0 接口 {path} 异常"

    wardrobe = api.get(ENDPOINTS["wardrobe_list"])
    assert wardrobe.status != 409, "关闭 P2 后 P1 不应被禁用"


@pytest.mark.p2
def test_reenable_intents(api: ApiClient, settings_sandbox):
    """[TC-P2-62] AC-D-07 重新开启：P2 接口恢复 200。"""
    _set_module(api, "intents", False)
    blocked = api.get(ENDPOINTS["intent_list"])
    if blocked.missing:
        pytest.skip("购买意图端点未实现（第 15 天交付）")
    assert blocked.status == 409

    _set_module(api, "intents", True)
    assert api.get(ENDPOINTS["intent_list"]).status == 200