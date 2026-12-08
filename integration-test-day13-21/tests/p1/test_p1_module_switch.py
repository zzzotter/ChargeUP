"""[TC-P1-30..33] P1 模块整体禁用开关（AC-C-04）。

禁用后：P1 接口应拒绝（409 MODULE_DISABLED），P0 主流程不受影响。
"""

from __future__ import annotations

import pytest

from itlib.contract import ENDPOINTS
from itlib.http import ApiClient

pytestmark = pytest.mark.p1


def _set_module(api: ApiClient, module: str, enabled: bool):
    response = api.patch(ENDPOINTS["settings"], json={"modules": {module: enabled}})
    if response.missing:
        pytest.skip("设置端点未实现（第 18 天交付）")
    assert response.status == 200, f"PATCH /settings 失败：{response.status} {response.text[:300]}"
    return response.json()


@pytest.mark.p1
def test_disable_wardrobe_blocks_p1_endpoints(api: ApiClient, settings_sandbox):
    """[TC-P1-30] AC-C-04 关闭 P1：物品列表返回 409 MODULE_DISABLED。"""
    body = _set_module(api, "wardrobe", False)
    assert body["modules"]["wardrobe"] is False, body

    listing = api.get(ENDPOINTS["wardrobe_list"])
    if listing.missing:
        pytest.skip("物品档案端点未实现（第 13 天交付），无法验证禁用效果")
    assert listing.status == 409, f"关闭 P1 后列表应 409，实际 {listing.status}：{listing.text[:200]}"
    assert listing.json()["code"] == "MODULE_DISABLED", listing.json()

    create = api.post(
        ENDPOINTS["wardrobe_create"],
        json={"name": "IT-关闭后建档", "price": 100, "purchasedAt": "2026-05-01"},
    )
    assert create.status == 409, f"关闭 P1 后建档应 409，实际 {create.status}"


@pytest.mark.p1
def test_disable_wardrobe_keeps_p0_working(api: ApiClient, settings_sandbox):
    """[TC-P1-31] AC-C-04 P0 不受影响：关闭 P1 后交易与统计仍 200。"""
    _set_module(api, "wardrobe", False)
    for path in ("/transactions", "/stats/summary", "/categories", "/budget"):
        response = api.get(path)
        assert response.status == 200, f"关闭 P1 后 {path} 异常：{response.status} {response.text[:200]}"


@pytest.mark.p1
def test_reenable_wardrobe_restores_access(api: ApiClient, settings_sandbox):
    """[TC-P1-32] AC-C-04 重新开启：接口恢复 200。"""
    _set_module(api, "wardrobe", False)
    blocked = api.get(ENDPOINTS["wardrobe_list"])
    if blocked.missing:
        pytest.skip("物品档案端点未实现（第 13 天交付）")
    assert blocked.status == 409

    _set_module(api, "wardrobe", True)
    assert api.get(ENDPOINTS["wardrobe_list"]).status == 200


@pytest.mark.p1
def test_settings_reflects_module_flag(api: ApiClient, settings_sandbox):
    """[TC-P1-33] AC-C-04 开关持久化：GET /settings 反映最新状态。"""
    _set_module(api, "wardrobe", False)
    current = api.get(ENDPOINTS["settings"]).json()
    assert current["modules"]["wardrobe"] is False