"""[TC-P1C-01..06] P1 物品档案契约：DTO 字段、分页、整数分、错误体。

对应验收项：AC-C-01、AC-A-01/03/06。
"""

from __future__ import annotations

import re

import pytest

from itlib.contract import ENDPOINTS
from itlib.factories import create_wardrobe
from itlib.http import ApiClient
from itlib.validators import (
    assert_dto,
    assert_error_response,
    assert_money,
    assert_no_float_money,
    assert_page,
    error_field_names,
)

pytestmark = pytest.mark.contract

_DATE_OR_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?([+-]\d{2}:\d{2}|Z)?)?$")


@pytest.mark.contract
def test_wardrobe_create_returns_contract_dto(api: ApiClient, cleanup, unique):
    """[TC-P1C-01] AC-C-01 建档返回：WardrobeItem 必填字段齐全且金额为整数分。"""
    item = create_wardrobe(api, cleanup, name=unique("IT-大衣"), price=69900, first_worn_at="2026-01-12")
    assert_dto(item, "WardrobeItem")
    assert_money(item["price"], "WardrobeItem.price")
    assert_money(item["dailyCost"], "WardrobeItem.dailyCost")
    assert isinstance(item["daysSince"], int)
    assert item["deletedAt"] is None
    assert_no_float_money(item)


@pytest.mark.contract
def test_wardrobe_detail_dto(api: ApiClient, cleanup, unique):
    """[TC-P1C-02] AC-C-01 详情返回：含 dailyCost / daysSince / wornTimeline（契约 §7.2）。"""
    created = create_wardrobe(api, cleanup, name=unique("IT-详情"), price=29900, first_worn_at="2026-03-02")
    detail = api.get(ENDPOINTS["wardrobe_detail"].format(id=created["id"]))
    assert detail.status == 200, detail.text[:300]
    body = detail.json()
    assert_dto(body, "WardrobeItem")
    if "wornTimeline" in body:
        assert isinstance(body["wornTimeline"], list)


@pytest.mark.contract
def test_wardrobe_list_is_page(api: ApiClient, cleanup, unique):
    """[TC-P1C-03] AC-C-01 列表返回 Page<WardrobeItem>（分页字段齐全）。"""
    create_wardrobe(api, cleanup, name=unique("IT-列表"), price=1000)
    response = api.get(ENDPOINTS["wardrobe_list"], params={"page": 1, "pageSize": 20})
    assert response.status == 200, response.text[:300]
    assert_page(response.json(), item_dto="WardrobeItem")


@pytest.mark.contract
def test_wardrobe_purchased_at_is_iso(api: ApiClient, cleanup, unique):
    """[TC-P1C-04] AC-C-01 购买时间：ISO 8601（日期或带时区时间）。"""
    item = create_wardrobe(api, cleanup, name=unique("IT-时间"), price=1000, purchased_at="2026-05-01")
    value = item["purchasedAt"]
    assert isinstance(value, str) and _DATE_OR_DATETIME.match(value), value


@pytest.mark.contract
def test_wardrobe_invalid_price_uses_contract_error(api: ApiClient):
    """[TC-P1C-05] AC-A-03/A-06 错误语义：负价格 422，且错误能指出 price 字段。

    说明：`details` 的结构（数组 vs 对象）由 `test_error_contract.py` 单独严格校验，
    这里只验证状态码、业务码与“能定位字段”这一行为语义。
    """
    response = api.post(
        ENDPOINTS["wardrobe_create"],
        json={"name": "IT-非法价格", "price": -1, "purchasedAt": "2026-05-01"},
    )
    if response.missing:
        pytest.skip("物品档案端点未实现（第 13 天交付）")
    body = assert_error_response(response, status=422, code="VALIDATION_ERROR")
    fields = error_field_names(body)
    assert any("price" in field for field in fields), f"错误未指向 price：{body.get('details')!r}"


@pytest.mark.contract
def test_wardrobe_float_price_rejected(api: ApiClient):
    """[TC-P1C-06] AC-A-06 整数分：浮点价格必须拒识。"""
    response = api.post(
        ENDPOINTS["wardrobe_create"],
        json={"name": "IT-浮点价格", "price": 12.34, "purchasedAt": "2026-05-01"},
    )
    if response.missing:
        pytest.skip("物品档案端点未实现（第 13 天交付）")
    assert response.status == 422, f"浮点金额应 422，实际 {response.status}：{response.text[:200]}"