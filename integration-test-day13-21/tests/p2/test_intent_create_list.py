"""[TC-P2-01..06] 意图预录与查询（第 15 天）。

对应验收项：AC-D-01、AC-A-03/05/06。
"""

from __future__ import annotations

import pytest

from itlib.contract import ENDPOINTS
from itlib.factories import create_intent
from itlib.http import ApiClient
from itlib.validators import assert_error_response

pytestmark = pytest.mark.p2


@pytest.mark.p2
def test_created_intent_defaults(api: ApiClient, cleanup, unique):
    """[TC-P2-01] AC-D-01 初始状态：CREATED，且未冷却、未决策、未延期。"""
    intent = create_intent(api, cleanup, item_name=unique("IT-默认意图"), price=129900)
    assert intent["status"] == "CREATED"
    assert intent["coolingEndsAt"] is None
    assert intent["decision"] is None
    assert intent["deferredOnce"] is False
    assert intent["createdAt"], "createdAt 缺失"


@pytest.mark.p2
def test_reason_is_optional(api: ApiClient, cleanup, unique):
    """[TC-P2-02] AC-D-01 可选字段：reason 为空也可创建。"""
    intent = create_intent(api, cleanup, item_name=unique("IT-无理由"), price=1000, reason=None)
    assert intent["reason"] in (None, "")


@pytest.mark.p2
def test_detail_matches_created(api: ApiClient, cleanup, unique):
    """[TC-P2-03] AC-D-01 详情一致性：GET 详情与创建返回一致。"""
    created = create_intent(api, cleanup, item_name=unique("IT-详情一致"), price=5000)
    detail = api.get(ENDPOINTS["intent_detail"].format(id=created["id"]))
    assert detail.status == 200, detail.text[:200]
    body = detail.json()
    for field in ("id", "itemName", "price", "status", "deferredOnce"):
        assert body[field] == created[field], f"{field} 不一致：{body[field]} != {created[field]}"


@pytest.mark.p2
def test_list_filters_by_status(api: ApiClient, cleanup, unique):
    """[TC-P2-04] AC-D-01 列表过滤：status=CREATED 时结果均为 CREATED。"""
    token = unique("IT-过滤意图")
    create_intent(api, cleanup, item_name=token, price=1000)
    response = api.get(ENDPOINTS["intent_list"], params={"status": "CREATED", "pageSize": 50})
    assert response.status == 200, response.text[:200]
    items = response.json()["items"]
    assert items, "列表为空，无法验证过滤"
    assert all(item["status"] == "CREATED" for item in items)


@pytest.mark.p2
def test_list_pagination(api: ApiClient, cleanup, unique):
    """[TC-P2-05] AC-A-08 分页：pageSize=1 时只返回 1 条且 total 稳定。"""
    for index in range(2):
        create_intent(api, cleanup, item_name=unique(f"IT-分页{index}"), price=1000)
    first = api.get(ENDPOINTS["intent_list"], params={"page": 1, "pageSize": 1}).json()
    second = api.get(ENDPOINTS["intent_list"], params={"page": 2, "pageSize": 1}).json()
    assert len(first["items"]) == 1
    assert first["total"] == second["total"]
    assert first["items"][0]["id"] != second["items"][0]["id"], "分页返回了重复数据"


@pytest.mark.p2
@pytest.mark.parametrize("bad", [0, -1, 99.5, True, "100"])
def test_invalid_price_rejected(api: ApiClient, bad):
    """[TC-P2-06] AC-D-01 价格校验：0/负/浮点/布尔/字符串一律 422。"""
    response = api.post(ENDPOINTS["intent_create"], json={"itemName": "IT-非法价格意图", "price": bad})
    if response.missing:
        pytest.skip("购买意图端点未实现（第 15 天交付）")
    body = assert_error_response(response, status=422, code="VALIDATION_ERROR")
    assert body["message"]