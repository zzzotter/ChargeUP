"""[TC-P1-01..08] 物品档案 CRUD（第 13 天）。

对应验收项：AC-C-01、AC-E-01（软删除）、AC-A-06（整数分）。
"""

from __future__ import annotations

import pytest

from itlib.contract import ENDPOINTS
from itlib.factories import create_wardrobe
from itlib.http import ApiClient
from itlib.validators import assert_money

pytestmark = pytest.mark.p1


@pytest.mark.p1
def test_create_wardrobe_echoes_fields(api: ApiClient, cleanup, unique):
    """[TC-P1-01] AC-C-01 建档：名称/价格/购买时间按提交值回显。"""
    name = unique("IT-回显")
    item = create_wardrobe(api, cleanup, name=name, price=12345, purchased_at="2026-04-01")
    assert item["name"] == name
    assert item["price"] == 12345
    assert str(item["purchasedAt"]).startswith("2026-04-01")


@pytest.mark.p1
def test_list_default_page_size(api: ApiClient, cleanup, unique):
    """[TC-P1-02] AC-A-08 默认分页：不传 pageSize 时按契约 20。"""
    create_wardrobe(api, cleanup, name=unique("IT-默认分页"), price=1000)
    response = api.get(ENDPOINTS["wardrobe_list"])
    assert response.status == 200, response.text[:200]
    assert response.json()["pageSize"] == 20


@pytest.mark.p1
def test_list_keyword_filter(api: ApiClient, cleanup, unique):
    """[TC-P1-03] AC-C-01 列表筛选：q 命中名称。"""
    token = unique("IT-筛选")
    create_wardrobe(api, cleanup, name=f"{token}-保温杯", price=1000)
    response = api.get(ENDPOINTS["wardrobe_list"], params={"q": token})
    assert response.status == 200, response.text[:200]
    items = response.json()["items"]
    assert items, "按名称关键字未命中刚创建的数据"
    assert all(token in item["name"] for item in items)


@pytest.mark.p1
def test_list_sorted_by_purchased_at_desc(api: ApiClient, cleanup, unique):
    """[TC-P1-04] AC-C-01 排序：sort=-purchasedAt 返回降序（新→旧）。"""
    token = unique("IT-排序")
    create_wardrobe(api, cleanup, name=f"{token}-旧", price=1000, purchased_at="2026-01-01")
    create_wardrobe(api, cleanup, name=f"{token}-新", price=1000, purchased_at="2026-06-01")
    response = api.get(ENDPOINTS["wardrobe_list"], params={"q": token, "sort": "-purchasedAt", "pageSize": 10})
    assert response.status == 200, response.text[:200]
    dates = [item["purchasedAt"] for item in response.json()["items"]]
    assert dates == sorted(dates, reverse=True), f"purchasedAt 未降序：{dates}"


@pytest.mark.p1
def test_patch_wardrobe_updates_fields(api: ApiClient, cleanup, unique):
    """[TC-P1-05] AC-C-01 编辑：名称/价格可改且持久化，金额仍为整数分。"""
    item = create_wardrobe(api, cleanup, name=unique("IT-原名"), price=1000)
    response = api.patch(
        ENDPOINTS["wardrobe_patch"].format(id=item["id"]),
        json={"name": "IT-改名", "price": 2500},
    )
    assert response.status == 200, response.text[:300]
    body = response.json()
    assert body["name"] == "IT-改名"
    assert_money(body["price"], "price")
    detail = api.get(ENDPOINTS["wardrobe_detail"].format(id=item["id"])).json()
    assert detail["price"] == 2500


@pytest.mark.p1
def test_patch_rejects_invalid_price(api: ApiClient, cleanup, unique):
    """[TC-P1-06] AC-A-06 编辑校验：负价格必须 422。"""
    item = create_wardrobe(api, cleanup, name=unique("IT-编辑校验"), price=1000)
    response = api.patch(ENDPOINTS["wardrobe_patch"].format(id=item["id"]), json={"price": -1})
    assert response.status == 422, f"负价格应 422，实际 {response.status}：{response.text[:200]}"


@pytest.mark.p1
def test_soft_delete_hides_from_list(api: ApiClient, cleanup, unique):
    """[TC-P1-07] AC-E-01 软删除：DELETE 后列表不可见、详情 404，数据不物理删除。"""
    item = create_wardrobe(api, cleanup, name=unique("IT-软删"), price=1000)
    response = api.delete(ENDPOINTS["wardrobe_delete"].format(id=item["id"]))
    assert response.status == 204, f"软删除应 204，实际 {response.status}：{response.text[:200]}"

    detail = api.get(ENDPOINTS["wardrobe_detail"].format(id=item["id"]))
    assert detail.status == 404, f"已删除物品详情应 404，实际 {detail.status}"

    listing = api.get(ENDPOINTS["wardrobe_list"], params={"q": item["name"]}).json()
    assert all(row["id"] != item["id"] for row in listing["items"]), "已删除物品仍出现在列表"


@pytest.mark.p1
def test_delete_twice_returns_404(api: ApiClient, cleanup, unique):
    """[TC-P1-08] AC-E-01 幂等删除：重复删除同一物品返回 404。"""
    item = create_wardrobe(api, cleanup, name=unique("IT-重复删"), price=1000)
    assert api.delete(ENDPOINTS["wardrobe_delete"].format(id=item["id"])).status == 204
    again = api.delete(ENDPOINTS["wardrobe_delete"].format(id=item["id"]))
    assert again.status == 404, f"重复删除应 404，实际 {again.status}"


@pytest.mark.p1
def test_zero_price_policy_is_explicit(api: ApiClient, cleanup, unique):
    """[TC-P1-09] AC-C-01 零价策略：契约未规定价格下限，允许“拒识”或“特殊处理”，但行为必须自洽。

    若 422：拒识即通过；若 201：必须 price=0 且 dailyCost=0，不得出现除零/负数。
    （契约缺口 B-06：是否强制 price>0 待三方冻结。）
    """
    response = api.post(
        ENDPOINTS["wardrobe_create"],
        json={"name": unique("IT-零价"), "price": 0, "purchasedAt": "2026-01-01"},
    )
    if response.missing:
        pytest.skip("物品档案端点未实现（第 13 天交付）")

    if response.status == 422:
        return  # 允许“拒识”策略

    assert response.status == 201, f"零价物品应 201 或 422，实际 {response.status}：{response.text[:200]}"
    body = response.json()
    item_id = body.get("id")
    if item_id:
        cleanup.append(lambda: api.delete(ENDPOINTS["wardrobe_delete"].format(id=item_id)))
    assert body["price"] == 0
    assert body["dailyCost"] == 0, f"零价物品 dailyCost 应为 0，实际 {body['dailyCost']}"