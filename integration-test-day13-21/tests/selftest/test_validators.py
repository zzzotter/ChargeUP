"""[TC-SELF-01..16] 断言原语自检：证明每个校验器既能通过也能失败。

这是本工程的质量门禁：如果某个校验器“永远为真”，对应缺陷就会漏检。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from itlib.http import Response
from itlib.validators import (
    assert_dto,
    assert_enum,
    assert_error_response,
    assert_iso8601,
    assert_money,
    assert_no_float_money,
    assert_no_secret,
    assert_page,
    assert_sorted_desc,
    assert_time_close,
)


def _resp(status: int, body: object) -> Response:
    return Response(
        status=status,
        headers={"content-type": "application/json"},
        body=body,
        text="{}",
        elapsed_ms=1.0,
        request_line="TEST /x",
    )


# --------------------------------------------------------------------- 金额
@pytest.mark.offline
def test_money_accepts_integer_cents():
    """[TC-SELF-01] AC-A-06 金额整数分：合法值通过。"""
    assert assert_money(0) == 0
    assert assert_money(1234) == 1234


@pytest.mark.offline
@pytest.mark.parametrize("bad", [12.34, -1, True, "100", None])
def test_money_rejects_non_integer_or_negative(bad):
    """[TC-SELF-02] AC-A-06 金额整数分：浮点/布尔/字符串/负值必须失败。"""
    with pytest.raises(AssertionError):
        assert_money(bad)


@pytest.mark.offline
def test_no_float_money_walks_nested_payload():
    """[TC-SELF-03] AC-A-06 嵌套对象里的浮点金额也必须被发现。"""
    assert_no_float_money({"price": 100, "items": [{"dailyCost": 50}]})
    with pytest.raises(AssertionError):
        assert_no_float_money({"items": [{"price": 12.5}]})


# --------------------------------------------------------------------- 时间
@pytest.mark.offline
def test_iso8601_requires_offset():
    """[TC-SELF-04] AC-A-07 时间契约：必须带时区偏移。"""
    assert_iso8601("2026-11-24T18:20:11+08:00", "occurredAt")
    assert_iso8601("2026-11-24T10:20:11Z", "occurredAt")
    assert_iso8601(None, "deletedAt", allow_none=True)
    with pytest.raises(AssertionError):
        assert_iso8601("2026-11-24T18:20:11", "occurredAt")
    with pytest.raises(AssertionError):
        assert_iso8601("2026/11/24 18:20", "occurredAt")
    with pytest.raises(AssertionError):
        assert_iso8601(None, "deletedAt")


@pytest.mark.offline
def test_time_close_tolerance():
    """[TC-SELF-05] 48h 断言带容差：超出容差必须失败。"""
    now = datetime.now(timezone.utc)
    ok = (now + timedelta(hours=48)).isoformat()
    late = (now + timedelta(hours=50)).isoformat()
    assert_time_close(ok, 48 * 3600, tolerance_seconds=300, reference=now)
    with pytest.raises(AssertionError):
        assert_time_close(late, 48 * 3600, tolerance_seconds=300, reference=now)


# --------------------------------------------------------------------- 枚举 / DTO
@pytest.mark.offline
def test_enum_rejects_unknown_value():
    """[TC-SELF-06] AC-A-05 枚举冻结：非法取值必须失败。"""
    assert_enum("CREATED", "IntentStatus", "status")
    with pytest.raises(AssertionError):
        assert_enum("PENDING", "IntentStatus", "status")


@pytest.mark.offline
def test_dto_reports_missing_fields():
    """[TC-SELF-07] AC-A-01 DTO 必填字段：缺失必须失败且信息包含字段名。"""
    with pytest.raises(AssertionError, match="similarity"):
        assert_dto({"itemId": "1", "name": "x", "dailyCost": 1, "purchasedAt": "2026-01-01T00:00:00+08:00"}, "SimilarMatch")


@pytest.mark.offline
def test_dto_allows_superset_but_flags_missing():
    """[TC-SELF-08] AC-A-01 DTO 超集允许：额外字段不失败，缺字段失败。"""
    full = {
        "itemId": "1",
        "name": "x",
        "similarity": 0.9,
        "dailyCost": 100,
        "purchasedAt": "2026-01-01T00:00:00+08:00",
        "extra": True,
    }
    assert_dto(full, "SimilarMatch")
    with pytest.raises(AssertionError):
        assert_dto({"itemId": "1"}, "SimilarMatch")


# --------------------------------------------------------------------- 分页
@pytest.mark.offline
def test_page_accepts_valid_payload():
    """[TC-SELF-09] AC-A-08 分页结构：合法响应通过。"""
    body = {"items": [{"id": "1"}], "page": 1, "pageSize": 20, "total": 1}
    assert assert_page(body)["total"] == 1


@pytest.mark.offline
@pytest.mark.parametrize(
    "broken",
    [
        {"items": [], "page": 1, "pageSize": 20},  # 缺 total
        {"items": [], "page": 0, "pageSize": 20, "total": 0},  # page < 1
        {"items": [], "page": 1, "pageSize": 101, "total": 0},  # 超上限
        {"items": [{"id": "1"}, {"id": "2"}], "page": 1, "pageSize": 1, "total": 2},  # 条数超 pageSize
        {"items": "x", "page": 1, "pageSize": 20, "total": 0},  # items 非数组
    ],
)
def test_page_rejects_broken_payload(broken):
    """[TC-SELF-10] AC-A-08 分页结构：结构破坏必须失败。"""
    with pytest.raises(AssertionError):
        assert_page(broken)


@pytest.mark.offline
def test_page_validates_item_dto():
    """[TC-SELF-11] AC-A-08 分页条目也应满足 DTO。"""
    good = {"items": [{"itemId": "1", "name": "x", "similarity": 0.5, "dailyCost": 1, "purchasedAt": "2026-01-01T00:00:00+08:00"}],
            "page": 1, "pageSize": 20, "total": 1}
    assert_page(good, item_dto="SimilarMatch")
    bad = {"items": [{"itemId": "1"}], "page": 1, "pageSize": 20, "total": 1}
    with pytest.raises(AssertionError):
        assert_page(bad, item_dto="SimilarMatch")


# --------------------------------------------------------------------- 错误体
@pytest.mark.offline
def test_error_response_accepts_contract_shape():
    """[TC-SELF-12] AC-A-03 错误体：{code,message,details[]} 通过。"""
    body = {"code": "VALIDATION_ERROR", "message": "校验失败", "details": [{"field": "price", "reason": "必须大于 0"}]}
    assert_error_response(_resp(422, body), status=422, code="VALIDATION_ERROR", details_required=True)


@pytest.mark.offline
def test_error_response_rejects_object_details():
    """[TC-SELF-13] AC-A-03 错误体：严格模式下 details 为对象必须失败。"""
    body = {"code": "VALIDATION_ERROR", "message": "校验失败", "details": {"requestId": "x", "errors": []}}
    with pytest.raises(AssertionError, match="details 必须是数组"):
        assert_error_response(_resp(422, body), status=422, strict_details=True)


@pytest.mark.offline
def test_error_response_lenient_mode_accepts_other_shapes():
    """[TC-SELF-14] AC-A-03 行为模式：默认不校验结构，避免一处偏差污染行为用例。"""
    body = {"code": "VALIDATION_ERROR", "message": "校验失败", "details": {"requestId": "x", "errors": []}}
    assert_error_response(_resp(422, body), status=422, code="VALIDATION_ERROR")


@pytest.mark.offline
def test_error_response_rejects_malformed_detail_item():
    """[TC-SELF-17] AC-A-03 错误体：严格模式下条目缺 field/reason 必须失败。"""
    body = {"code": "VALIDATION_ERROR", "message": "x", "details": [{"field": "price"}]}
    with pytest.raises(AssertionError, match="reason"):
        assert_error_response(_resp(422, body), strict_details=True)


# --------------------------------------------------------------------- 排序 / 密钥
@pytest.mark.offline
def test_sorted_desc():
    """[TC-SELF-15] AC-B-05 排序：降序断言可失败。"""
    assert_sorted_desc([{"v": 3}, {"v": 2}, {"v": 2}], "v")
    with pytest.raises(AssertionError):
        assert_sorted_desc([{"v": 1}, {"v": 3}], "v")


@pytest.mark.offline
def test_secret_scan():
    """[TC-SELF-16] AC-E-03 密钥保护：特征串扫描可失败。"""
    assert_no_secret("normal text")
    with pytest.raises(AssertionError):
        assert_no_secret("Authorization: Bearer sk-live-123")