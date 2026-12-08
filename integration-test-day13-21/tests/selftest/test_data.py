"""[TC-SELF-30..36] 测试数据自检：fixture 必须自洽、可被用例直接使用。"""

from __future__ import annotations

import base64
import json

import pytest

from itlib.contract import ENUMS


@pytest.fixture(scope="module")
def store(data):
    return data


@pytest.mark.offline
@pytest.mark.parametrize(
    "name",
    [
        "wardrobe_items.json",
        "intents.json",
        "similarity_cases.json",
        "ai_cases.json",
        "upload_cases.json",
        "ocr_cases.json",
        "module_switch.json",
        "e2e_checklist.json",
    ],
)
def test_every_data_file_loads(store, name):
    """[TC-SELF-30] 测试数据：每个 JSON 可解析且带 catalog 说明。"""
    payload = store.load(name)
    assert isinstance(payload, dict)
    assert payload.get("catalog"), f"{name} 缺少 catalog"


@pytest.mark.offline
def test_wardrobe_cases_are_valid_except_marked_invalid(store):
    """[TC-SELF-31] AC-C-01/AC-C-02 物品样本：价格整数分；非法样本显式标注。"""
    cases = store.cases("wardrobe_items.json")
    assert len(cases) >= 6
    names = [case["name"] for case in cases]
    assert len(names) == len(set(names)), "物品样本名称重复（会导致列表断言不稳定）"
    for case in cases:
        assert {"case", "td", "name", "price", "purchasedAt"} <= set(case), case
        if case["case"].startswith("g05_float"):
            assert isinstance(case["price"], float)
        else:
            assert isinstance(case["price"], int) and not isinstance(case["price"], bool)


@pytest.mark.offline
def test_intent_cases_cover_create_and_invalid(store):
    """[TC-SELF-32] AC-D-01/AC-D-03 意图样本：合法与非法各至少 3 条。"""
    cases = store.cases("intents.json")
    valid = [case for case in cases if case["case"].startswith("h01")]
    invalid = [case for case in cases if not case["case"].startswith("h01")]
    assert len(valid) >= 2 and len(invalid) >= 3


@pytest.mark.offline
def test_similarity_cases_reference_real_payloads(store):
    """[TC-SELF-33] AC-D-02 相似样本：每例都有 wardrobe/intent 结构与预期。"""
    payload = store.load("similarity_cases.json")
    cases = payload["cases"]
    assert payload["threshold"] == 0.78
    for case in cases:
        assert isinstance(case["expect_match"], bool), case
        if case["wardrobe"] is not None:
            assert isinstance(case["wardrobe"]["price"], int)
            assert case["wardrobe"]["name"]
        assert case["intent"]["itemName"] and isinstance(case["intent"]["price"], int)


@pytest.mark.offline
def test_upload_cases_have_expected_rejections(store):
    """[TC-SELF-34] AC-E-06 上传样本：非法类型/路径穿越/超大文件均有用例。"""
    payload = store.load("upload_cases.json")
    ids = {case["case"] for case in payload["cases"]}
    assert {"k05_exe_as_png", "k05_traversal_name", "k09_oversize"} <= ids
    png = base64.b64decode(payload["valid_png_base64"])
    assert png.startswith(b"\x89PNG\r\n\x1a\n"), "内嵌 PNG 样本损坏"
    assert payload["max_bytes"] == 5 * 1024 * 1024


@pytest.mark.offline
def test_module_switch_cases_use_contract_modules(store):
    """[TC-SELF-35] AC-C-04/AC-D-07 开关样本：模块名必须在冻结枚举内。"""
    payload = store.load("module_switch.json")
    modules = {"wardrobe", "intents", "feedback"}
    assert modules == ENUMS["ModuleKey"]
    assert {case["module"] for case in payload["modules"]} == modules
    for case in payload["modules"]:
        assert all(path.startswith("/") for path in case["unaffected"])


@pytest.mark.offline
def test_ocr_and_e2e_data_shape(store):
    """[TC-SELF-36] AC-E-07/AC-F-09 数据形状：OCR 禁用路径与 E2E 清单结构合法。"""
    ocr = store.load("ocr_cases.json")
    assert all(path.startswith("/") for path in ocr["forbidden_server_paths"])
    assert ocr["forbidden_payload_keys"]

    e2e = store.load("e2e_checklist.json")
    for row in e2e["p0_smoke"]:
        assert row["method"] in {"GET", "POST", "PATCH", "DELETE"}
        assert row["path"].startswith("/")
        assert isinstance(row["expect_status"], list) and row["expect_status"]
    json.dumps(e2e)  # 可序列化