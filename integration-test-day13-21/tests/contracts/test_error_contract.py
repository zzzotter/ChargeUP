"""[TC-ERR-01..03] 错误响应契约：统一包裹、details 结构、错误码与追踪标识。

严格依据冻结契约 §7.4/§7.5：
- `ApiError = { code, message, details?: { field: string; reason: string }[] }`
- `code` 为稳定枚举，`X-Request-ID` 可追溯。
本文件只放“结构级”断言；业务用例只校验状态码/字段定位，避免一处结构偏差污染大量行为用例。
"""

from __future__ import annotations

import pytest

from itlib.contract import ENDPOINTS, ERROR_CODES
from itlib.http import ApiClient
from itlib.validators import assert_error_response

pytestmark = pytest.mark.contract


@pytest.mark.contract
def test_error_envelope_and_request_id(api: ApiClient, cleanup, unique):
    """[TC-ERR-01] AC-A-03/A-04 错误包裹：404 含 code/message/details，且 requestId 可追溯。"""
    response = api.get("/transactions/999999")
    assert response.status == 404
    body = assert_error_response(response, status=404, code="NOT_FOUND")

    # 追踪标识：响应头与错误体必须一致（契约 §7.4 的可追溯要求）
    header_id = response.headers.get("x-request-id")
    details = body.get("details")
    embedded = None
    if isinstance(details, dict):
        embedded = details.get("requestId")
    assert header_id, "响应缺少 X-Request-ID"
    if embedded is not None:
        assert embedded == header_id, f"响应头 requestId({header_id}) 与错误体({embedded}) 不一致"


@pytest.mark.contract
def test_validation_error_details_is_contract_array(api: ApiClient, unique):
    """[TC-ERR-02] AC-A-03 错误结构：422 的 details 必须是 [{field,reason}] 数组（§7.4）。"""
    response = api.post(
        ENDPOINTS["intent_create"],
        json={"itemName": unique("IT-错误结构"), "price": -1},
    )
    if response.missing:
        pytest.skip("购买意图端点未实现（第 15 天交付）")
    body = assert_error_response(
        response, status=422, code="VALIDATION_ERROR", details_required=True, strict_details=True
    )

    details = body.get("details")
    assert isinstance(details, list), (
        "details 必须为数组 [{field,reason}]（冻结契约 §7.4）；"
        f"实际类型 {type(details).__name__}：{details!r}。"
        "若实现采用 FastAPI 原生 {requestId, errors[]}，需三方回写契约后再改断言"
    )
    for index, item in enumerate(details):
        assert isinstance(item, dict), f"details[{index}] 必须是对象：{item!r}"
        assert isinstance(item.get("field"), str) and item["field"], f"details[{index}] 缺少 field"
        assert isinstance(item.get("reason"), str) and item["reason"], f"details[{index}] 缺少 reason"


@pytest.mark.contract
def test_error_code_matches_http_status(api: ApiClient, cleanup, unique):
    """[TC-ERR-03] AC-A-04 状态码映射：405/409/422 的业务码与 §7.5 一致。"""
    tx = api.post(
        "/transactions",
        json={
            "merchant": unique("IT-错误码"),
            "amount": 100,
            "direction": "EXPENSE",
            "occurredAt": "2026-12-01T10:00:00+08:00",
        },
    )
    if tx.missing:
        pytest.skip("交易端点未实现")
    tx_id = tx.json()["id"]
    cleanup.append(lambda: api.delete(f"/transactions/{tx_id}"))

    forbidden = api.delete(f"/transactions/{tx_id}", params={"hard": "true"})
    assert forbidden.status == 405
    assert forbidden.json()["code"] == "HARD_DELETE_FORBIDDEN"

    missing = api.get("/transactions/999999")
    assert missing.status == ERROR_CODES["NOT_FOUND"]
    assert missing.json()["code"] == "NOT_FOUND"

    invalid = api.post("/transactions", json={"merchant": "", "amount": 0})
    assert invalid.status == ERROR_CODES["VALIDATION_ERROR"]
    assert invalid.json()["code"] == "VALIDATION_ERROR"