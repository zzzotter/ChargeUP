"""断言原语。

设计原则：
1. 每个原语只校验一条契约，失败信息必须能直接定位（字段名 + 实际值 + 契约出处）。
2. 原语本身可被单元测试（见 tests/selftest/test_validators.py），防止“永远为真”的假断言。
3. 不吞异常：不符合即 AssertionError，由 pytest 记为 fail。
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping, Sequence

from itlib.contract import (
    DTO_FIELDS,
    ENUMS,
    MAX_PAGE_SIZE,
    MONEY_FIELDS,
    TIME_FIELDS,
)

_ISO_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,6})?)?([+-]\d{2}:\d{2}|Z)$"
)


# --------------------------------------------------------------------- 基础类型
def assert_money(value: Any, field: str = "amount", *, allow_zero: bool = True) -> int:
    """金额必须是整数「分」，拒绝 float / bool / 字符串。"""
    assert not isinstance(value, bool), f"{field} 不得为布尔值：{value!r}（SRS 2.3 整数分）"
    assert isinstance(value, int), f"{field} 必须是整数分，实际 {type(value).__name__}：{value!r}"
    assert not isinstance(value, float), f"{field} 严禁浮点：{value!r}"
    if allow_zero:
        assert value >= 0, f"{field} 不得为负：{value!r}"
    else:
        assert value > 0, f"{field} 必须大于 0：{value!r}"
    return value


def assert_no_float_money(payload: Any, *, path: str = "$") -> None:
    """递归检查所有金额字段：出现浮点即失败（覆盖嵌套列表/对象）。"""
    if isinstance(payload, Mapping):
        for key, value in payload.items():
            child = f"{path}.{key}"
            if key in MONEY_FIELDS:
                assert_money(value, child)
            else:
                assert_no_float_money(value, path=child)
    elif isinstance(payload, Sequence) and not isinstance(payload, (str, bytes)):
        for index, value in enumerate(payload):
            assert_no_float_money(value, path=f"{path}[{index}]")


def assert_iso8601(value: Any, field: str, *, allow_none: bool = False) -> None:
    if value is None:
        assert allow_none, f"{field} 不得为空"
        return
    assert isinstance(value, str), f"{field} 必须是 ISO 8601 字符串，实际 {type(value).__name__}"
    assert _ISO_RE.match(value), f"{field} 必须带时区偏移（如 +08:00）：{value!r}"
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    assert parsed.tzinfo is not None, f"{field} 缺少时区信息：{value!r}"


def assert_enum(value: Any, enum_name: str, field: str) -> None:
    allowed = ENUMS[enum_name]
    assert isinstance(value, str), f"{field} 必须是字符串枚举，实际 {type(value).__name__}：{value!r}"
    assert value in allowed, f"{field} 取值 {value!r} 不在冻结枚举 {sorted(allowed)} 内"


def assert_dto(payload: Any, dto_name: str, *, allow_extra: bool = True) -> Mapping[str, Any]:
    """断言 DTO 必填字段齐全；额外字段默认允许（超集不违约）。"""
    assert isinstance(payload, Mapping), f"{dto_name} 必须是对象，实际 {type(payload).__name__}"
    required = DTO_FIELDS[dto_name]
    missing = [field for field in required if field not in payload]
    assert not missing, f"{dto_name} 缺少契约字段 {missing}（§7.4）；实际字段：{sorted(payload)}"
    if not allow_extra:
        extra = sorted(set(payload) - set(required))
        assert not extra, f"{dto_name} 出现契约外字段 {extra}（§7.4）"
    for field in required:
        if field in MONEY_FIELDS and payload[field] is not None:
            assert_money(payload[field], f"{dto_name}.{field}")
        if field in TIME_FIELDS:
            assert_iso8601(payload[field], f"{dto_name}.{field}", allow_none=True)
    return payload


# --------------------------------------------------------------------- 响应结构
def assert_page(body: Any, *, item_dto: str | None = None) -> Mapping[str, Any]:
    """分页响应：{items,page,pageSize,total}，且 pageSize 在 1..100。"""
    assert isinstance(body, Mapping), f"分页响应必须是对象，实际 {type(body).__name__}：{body!r}"
    assert_dto(body, "Page")
    items = body["items"]
    assert isinstance(items, list), "items 必须是数组"
    assert isinstance(body["page"], int) and not isinstance(body["page"], bool), "page 必须是整数"
    assert body["page"] >= 1, f"page 从 1 开始，实际 {body['page']}"
    assert isinstance(body["pageSize"], int) and not isinstance(body["pageSize"], bool), "pageSize 必须是整数"
    assert 1 <= body["pageSize"] <= MAX_PAGE_SIZE, f"pageSize 必须在 1..{MAX_PAGE_SIZE}，实际 {body['pageSize']}"
    assert isinstance(body["total"], int) and body["total"] >= 0, "total 必须是非负整数"
    assert len(items) <= body["pageSize"], (
        f"返回条数 {len(items)} 超过 pageSize {body['pageSize']}（服务端未按分页截断）"
    )
    if item_dto:
        for index, item in enumerate(items):
            assert_dto(item, item_dto)
    return body


def assert_error_response(
    response: Any,
    *,
    status: int | None = None,
    code: str | None = None,
    details_required: bool = False,
    strict_details: bool = False,
) -> Mapping[str, Any]:
    """错误体契约：{code,message,details?}。

    默认只校验统一包裹与业务码（行为用例用）；`strict_details=True` 时额外要求
    `details` 为 §7.4 规定的 [{field,reason}] 数组——结构级断言集中在
    `tests/contracts/test_error_contract.py`，避免一处结构偏差污染大量行为用例。
    """
    if status is not None:
        assert response.status == status, (
            f"{response.request_line} 期望 HTTP {status}，实际 {response.status}：{response.text[:300]}"
        )
    body = response.body
    assert isinstance(body, Mapping), (
        f"错误响应必须是 JSON 对象，实际 {type(body).__name__}：{response.text[:300]!r}"
    )
    assert isinstance(body.get("code"), str) and body["code"], f"错误体缺少 code：{body!r}"
    assert isinstance(body.get("message"), str) and body["message"], f"错误体缺少 message：{body!r}"
    if code is not None:
        assert body["code"] == code, f"期望 code={code}，实际 {body['code']}（message={body.get('message')}）"
    if "details" in body and body["details"] is not None:
        details = body["details"]
        if strict_details or details_required:
            assert isinstance(details, list), (
                "details 必须是数组 [{field,reason}]（§7.4 ApiError）；"
                f"实际为 {type(details).__name__}：{details!r}。"
                "若实现返回 {requestId,errors[]}，需三方回写契约或修改实现"
            )
            for index, item in enumerate(details):
                assert isinstance(item, Mapping), f"details[{index}] 必须是对象：{item!r}"
                assert isinstance(item.get("field"), str) and item["field"], f"details[{index}] 缺少 field"
                assert isinstance(item.get("reason"), str) and item["reason"], f"details[{index}] 缺少 reason"
    elif details_required:
        assert False, f"期望 details 数组但缺失：{body!r}"
    return body


# --------------------------------------------------------------------- 业务断言
def assert_sorted_desc(items: Iterable[Mapping[str, Any]], key: str, *, field: str | None = None) -> None:
    """按 key 降序断言（允许相等值相邻）。"""
    values = [item[key] for item in items]
    for previous, current in zip(values, values[1:]):
        assert current <= previous, (
            f"{field or key} 未按降序排列：{previous!r} 在 {current!r} 之前"
        )


def assert_time_close(
    actual_iso: str,
    expected_delta_seconds: float,
    *,
    tolerance_seconds: float = 300,
    field: str = "coolingEndsAt",
    reference: datetime | None = None,
) -> None:
    """断言某个时间 ≈ 参照时间 + 预期时长（默认容忍 5 分钟，避免时钟抖动/网络延迟）。"""
    assert_iso8601(actual_iso, field)
    parsed = datetime.fromisoformat(actual_iso.replace("Z", "+00:00"))
    base = reference or datetime.now(timezone.utc)
    delta = (parsed - base).total_seconds()
    assert abs(delta - expected_delta_seconds) <= tolerance_seconds, (
        f"{field} 与参照时间相差 {delta:.0f}s，期望 {expected_delta_seconds:.0f}s"
        f"（容差 {tolerance_seconds:.0f}s）"
    )


def assert_no_secret(text: str, *, secrets: Sequence[str] = ("sk-", "DEEPSEEK_API_KEY", "api_key", "apikey")) -> None:
    lowered = text.lower()
    for marker in secrets:
        assert marker.lower() not in lowered, f"发现疑似密钥特征串 {marker!r}（SRS 4.2 密钥仅后端环境变量）"


def error_field_names(payload: Any) -> list[str]:
    """从错误体中提取字段名，兼容契约数组与 FastAPI 对象两种 details 形态。

    仅用于“字段能被指出”的行为断言；`details` 结构本身是否符合契约，由
    `tests/contracts/test_error_contract.py` 单独严格断言（不在这里放宽）。
    """
    if not isinstance(payload, Mapping):
        return []
    details = payload.get("details")
    names: list[str] = []
    if isinstance(details, list):
        for item in details:
            if isinstance(item, Mapping) and isinstance(item.get("field"), str):
                names.append(item["field"])
    elif isinstance(details, Mapping):
        for item in details.get("errors") or []:
            if isinstance(item, Mapping):
                loc = item.get("loc") or []
                if loc:
                    names.append(str(loc[-1]))
    return names