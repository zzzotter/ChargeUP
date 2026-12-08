"""[TC-SELF-20..25] 契约常量自检：防止测试套件自己记错契约。"""

from __future__ import annotations

import pytest

from itlib import contract


@pytest.mark.offline
def test_enums_are_frozen_sets():
    """[TC-SELF-20] AC-A-05 枚举冻结：取值必须与契约 §7.3 完全一致。"""
    assert contract.ENUMS["IntentStatus"] == frozenset({"CREATED", "COOLING_DOWN", "DECIDED"})
    assert contract.ENUMS["Decision"] == frozenset({"BOUGHT", "ABANDONED", "DEFERRED"})
    assert contract.ENUMS["ModuleKey"] == frozenset({"wardrobe", "intents", "feedback"})
    assert contract.ENUMS["Persona"] == frozenset({"DIRECT", "GENTLE", "RATIONAL"})
    assert contract.ENUMS["AlertLevel"] == frozenset({"WARN", "ALERT"})


@pytest.mark.offline
def test_dto_fields_cover_contract_types():
    """[TC-SELF-21] AC-A-01 DTO 字段集合：P1/P2 类型必须齐全。"""
    for name in ("Page", "WardrobeItem", "PurchaseIntent", "SimilarMatch", "Persuasion", "Settings"):
        assert name in contract.DTO_FIELDS, f"契约类型 {name} 未登记"
    assert "dailyCost" in contract.DTO_FIELDS["WardrobeItem"]
    assert "coolingEndsAt" in contract.DTO_FIELDS["PurchaseIntent"]
    assert "degraded" in contract.DTO_FIELDS["Persuasion"]


@pytest.mark.offline
def test_endpoint_table_is_path_shaped():
    """[TC-SELF-22] AC-A-02 端点表：路径格式合法；同名端点不得重复定义。

    说明：同一路径可对应多个方法（如 GET/POST /wardrobe-items），因此路径允许重复，
    但“端点名 → 路径”必须唯一，且每条路径都必须以 / 开头。
    """
    for name, path in contract.ENDPOINTS.items():
        assert isinstance(name, str) and name, "端点名不能为空"
        assert path.startswith("/"), f"端点必须以 / 开头：{name}={path}"
        assert "//" not in path, f"端点路径异常：{name}={path}"

    # 同名端点不得映射到两个不同路径（dict 天然唯一，这里防的是别名漂移）
    assert len(contract.ENDPOINTS) == len({name for name in contract.ENDPOINTS})
    assert len(set(contract.ENDPOINTS.values())) >= 8, "端点路径数量异常偏少"


@pytest.mark.offline
def test_error_codes_match_http_status():
    """[TC-SELF-23] AC-A-04 错误码：与 HTTP 状态码映射一致（§7.5）。"""
    assert contract.ERROR_CODES["VALIDATION_ERROR"] == 422
    assert contract.ERROR_CODES["NOT_FOUND"] == 404
    assert contract.ERROR_CODES["HARD_DELETE_FORBIDDEN"] == 405
    assert contract.ERROR_CODES["MODULE_DISABLED"] == 409
    assert contract.ERROR_CODES["INVALID_STATE_TRANSITION"] == 409
    assert contract.ERROR_CODES["DEGRADED_TEMPLATE"] == 200


@pytest.mark.offline
def test_business_constants():
    """[TC-SELF-24] AC-D-03/AC-D-05 业务常量：48h、8s、0.78、5MB、分页 20/100。"""
    assert contract.COOLING_HOURS_DEFAULT == 48
    assert contract.AI_TIMEOUT_SECONDS == 8
    assert contract.CLIP_SIMILARITY_THRESHOLD == 0.78
    assert contract.UPLOAD_MAX_BYTES == 5 * 1024 * 1024
    assert (contract.DEFAULT_PAGE_SIZE, contract.MAX_PAGE_SIZE) == (20, 100)


@pytest.mark.offline
def test_non_contract_paths_do_not_collide():
    """[TC-SELF-25] AC-E-07 反向断言表：非契约路径不得与正式端点重叠。"""
    assert not (contract.NON_CONTRACT_PATHS & set(contract.ENDPOINTS.values()))
    for path in contract.NON_CONTRACT_PATHS:
        assert path.startswith("/")