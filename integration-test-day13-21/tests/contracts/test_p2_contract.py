"""[TC-P2C-01..08] P2 购买意图契约：DTO、枚举、分页、相似/劝阻/设置的响应结构。

对应验收项：AC-D-01、AC-D-02、AC-D-05、AC-D-06、AC-A-01/03/05。
"""

from __future__ import annotations

import pytest

from itlib.contract import ENDPOINTS
from itlib.factories import create_intent
from itlib.http import ApiClient
from itlib.validators import (
    assert_dto,
    assert_enum,
    assert_error_response,
    assert_money,
    assert_no_float_money,
    assert_page,
    error_field_names,
)

pytestmark = pytest.mark.contract


@pytest.mark.contract
def test_intent_create_returns_created(api: ApiClient, cleanup, unique):
    """[TC-P2C-01] AC-D-01 意图预录：初始状态 CREATED，decision/deferredOnce/coolingEndsAt 为空。"""
    intent = create_intent(api, cleanup, item_name=unique("IT-降噪耳机"), price=129900, reason="通勤")
    assert_dto(intent, "PurchaseIntent")
    assert_enum(intent["status"], "IntentStatus", "status")
    assert intent["status"] == "CREATED", f"初始状态必须是 CREATED，实际 {intent['status']}"
    assert intent["decision"] is None
    assert intent["deferredOnce"] is False
    assert intent["coolingEndsAt"] is None
    assert_money(intent["price"], "PurchaseIntent.price")
    assert_no_float_money(intent)


@pytest.mark.contract
def test_intent_detail_dto(api: ApiClient, cleanup, unique):
    """[TC-P2C-02] AC-D-01 意图详情：含 coolingEndsAt、decision、deferredOnce（§7.2）。"""
    created = create_intent(api, cleanup, item_name=unique("IT-详情意图"), price=8800)
    response = api.get(ENDPOINTS["intent_detail"].format(id=created["id"]))
    assert response.status == 200, response.text[:300]
    assert_dto(response.json(), "PurchaseIntent")


@pytest.mark.contract
def test_intent_list_is_page(api: ApiClient, cleanup, unique):
    """[TC-P2C-03] AC-D-01 意图列表：Page<PurchaseIntent>，支持 status 过滤。"""
    create_intent(api, cleanup, item_name=unique("IT-列表意图"), price=1000)
    response = api.get(ENDPOINTS["intent_list"], params={"page": 1, "pageSize": 20, "status": "CREATED"})
    assert response.status == 200, response.text[:300]
    body = assert_page(response.json(), item_dto="PurchaseIntent")
    for item in body["items"]:
        assert item["status"] == "CREATED"


@pytest.mark.contract
def test_similar_returns_match_list(api: ApiClient, cleanup, unique):
    """[TC-P2C-04] AC-D-02 相似检测：返回 SimilarMatch 数组（相似度 0..1）。"""
    from itlib.factories import create_wardrobe

    create_wardrobe(api, cleanup, name=unique("IT-AirForce1-白"), price=79900)
    intent = create_intent(api, cleanup, item_name=unique("IT-AirForce1-黑"), price=79900)
    response = api.post(ENDPOINTS["intent_similar"].format(id=intent["id"]))
    if response.missing:
        pytest.skip("相似检测端点未实现（第 17 天交付）")
    assert response.status == 200, response.text[:300]
    body = response.json()
    assert isinstance(body, list), f"相似结果必须是数组，实际 {type(body).__name__}"
    for item in body:
        assert_dto(item, "SimilarMatch")
        assert 0 <= item["similarity"] <= 1, item
        assert_money(item["dailyCost"], "SimilarMatch.dailyCost")


@pytest.mark.contract
def test_persuasion_returns_contract_dto(api: ApiClient, cleanup, unique):
    """[TC-P2C-05] AC-D-06 劝阻返回：Persuasion{text,persona,degraded,workHours}。"""
    intent = create_intent(api, cleanup, item_name=unique("IT-劝阻"), price=20000)
    response = api.post(ENDPOINTS["intent_persuasion"].format(id=intent["id"]), json={"persona": "DIRECT"})
    if response.missing:
        pytest.skip("劝阻端点未实现（第 18 天交付）")
    assert response.status == 200, response.text[:400]
    body = response.json()
    assert_dto(body, "Persuasion")
    assert body["text"].strip(), "劝阻文案不得为空"
    assert isinstance(body["degraded"], bool), "degraded 必须是布尔值"
    assert_enum(body["persona"], "Persona", "persona")


@pytest.mark.contract
def test_settings_dto_and_modules(api: ApiClient):
    """[TC-P2C-06] AC-C-04/AC-D-07 设置：hourlyRate/persona/modules 三键齐全。"""
    response = api.get(ENDPOINTS["settings"])
    if response.missing:
        pytest.skip("设置端点未实现（第 18 天交付）")
    assert response.status == 200, response.text[:300]
    body = response.json()
    assert_dto(body, "Settings")
    assert_dto(body["modules"], "Modules")
    for name, enabled in body["modules"].items():
        assert isinstance(enabled, bool), f"modules.{name} 必须是布尔值"


@pytest.mark.contract
def test_intent_invalid_price_error_contract(api: ApiClient):
    """[TC-P2C-07] AC-D-01 错误语义：负价格 422，且错误能指出 price 字段。

    `details` 结构由 `test_error_contract.py` 单独严格校验；这里只断状态码与字段定位。
    """
    response = api.post(ENDPOINTS["intent_create"], json={"itemName": "IT-非法价格意图", "price": -1})
    if response.missing:
        pytest.skip("购买意图端点未实现（第 15 天交付）")
    body = assert_error_response(response, status=422, code="VALIDATION_ERROR")
    fields = error_field_names(body)
    assert any("price" in field for field in fields), f"错误未指向 price：{body.get('details')!r}"


@pytest.mark.contract
def test_decision_enum_is_validated(api: ApiClient, cleanup, unique):
    """[TC-P2C-08] AC-D-03 决策枚举：非法取值必须 422（不得静默接受）。"""
    intent = create_intent(api, cleanup, item_name=unique("IT-枚举"), price=100)
    response = api.post(ENDPOINTS["intent_decision"].format(id=intent["id"]), json={"decision": "REFUNDED"})
    if response.missing:
        pytest.skip("决策端点未实现（第 16 天交付）")
    assert response.status == 422, f"非法 decision 应 422，实际 {response.status}：{response.text[:200]}"