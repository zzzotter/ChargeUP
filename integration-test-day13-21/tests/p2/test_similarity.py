"""[TC-P2-30..34] 相似度检测（第 17 天）。

策略：
- 契约级：返回 SimilarMatch 数组、similarity∈[0,1]、按相似度降序、dailyCost 整数分；
- 业务级：同款不同色应检出；不同品类不应误报；
- CLIP 未就绪时允许模拟结果，但**格式必须一致**（AC-D-02）。
对应验收项：AC-D-02、TD-I-01/02/04。
"""

from __future__ import annotations

import pytest

from itlib.contract import ENDPOINTS
from itlib.factories import create_intent, create_wardrobe
from itlib.http import ApiClient
from itlib.validators import assert_dto, assert_money, assert_sorted_desc

pytestmark = pytest.mark.p2


def _similar(api: ApiClient, intent_id: str):
    response = api.post(ENDPOINTS["intent_similar"].format(id=intent_id))
    if response.missing:
        pytest.skip("相似检测端点未实现（第 17 天交付）")
    assert response.status == 200, f"相似检测失败：{response.status} {response.text[:300]}"
    body = response.json()
    assert isinstance(body, list), f"相似结果必须是数组，实际 {type(body).__name__}"
    return body


@pytest.mark.p2
def test_similar_result_shape(api: ApiClient, cleanup, unique, data):
    """[TC-P2-30] AC-D-02 返回结构：SimilarMatch 字段齐全、相似度 0..1、金额整数分。"""
    cases = data.load("similarity_cases.json")["cases"]
    wardrobe = cases[0]["wardrobe"]
    create_wardrobe(api, cleanup, name=f"{wardrobe['name']}-{unique('样本')}", price=wardrobe["price"])
    intent = create_intent(api, cleanup, item_name=f"{cases[0]['intent']['itemName']}-{unique('意图')}", price=cases[0]["intent"]["price"])

    matches = _similar(api, intent["id"])
    for item in matches:
        assert_dto(item, "SimilarMatch")
        assert 0 <= item["similarity"] <= 1, item
        assert_money(item["dailyCost"], "SimilarMatch.dailyCost")
    assert_sorted_desc(matches, "similarity")


@pytest.mark.p2
def test_same_item_different_color_is_detected(api: ApiClient, cleanup, unique, data):
    """[TC-P2-31] AC-D-02 同款不同色（TD-I-01）：匹配列表应包含刚建档的同一款物品。"""
    case = data.load("similarity_cases.json")["cases"][0]
    tag = unique("AF1")
    wardrobe = create_wardrobe(api, cleanup, name=f"{case['wardrobe']['name']} {tag}", price=case["wardrobe"]["price"])
    intent = create_intent(api, cleanup, item_name=f"{case['intent']['itemName']} {tag}", price=case["intent"]["price"])

    matches = _similar(api, intent["id"])
    assert matches, "同款不同色未检出任何相似项（元数据粗筛应至少命中同款）"
    assert any(str(item["itemId"]) == str(wardrobe["id"]) for item in matches), (
        "匹配列表未包含刚建档的同款物品：" f"{[item['itemId'] for item in matches]}"
    )


@pytest.mark.p2
def test_unrelated_item_not_matched(api: ApiClient, cleanup, unique, data):
    """[TC-P2-32] AC-D-02 不误报（TD-I-02）：完全不同的商品不得出现在匹配列表。

    两侧使用**不同的**随机后缀，避免“同一 tag 导致名称相似”这一测试自身干扰。
    """
    case = data.load("similarity_cases.json")["cases"][2]
    wardrobe_tag = unique("无关甲")
    intent_tag = unique("无关乙")
    wardrobe = create_wardrobe(
        api, cleanup, name=f"{case['wardrobe']['name']} {wardrobe_tag}", price=case["wardrobe"]["price"]
    )
    intent = create_intent(
        api, cleanup, item_name=f"{case['intent']['itemName']} {intent_tag}", price=case["intent"]["price"]
    )

    matches = _similar(api, intent["id"])
    matched_ids = {str(item["itemId"]) for item in matches}
    assert str(wardrobe["id"]) not in matched_ids, "无关商品被误报为相似"


@pytest.mark.p2
def test_similarity_scores_are_bounded(api: ApiClient, cleanup, unique, data):
    """[TC-P2-33] AC-D-02 分数边界：所有匹配 similarity 必须在 [0,1]，且不出现 NaN。"""
    case = data.load("similarity_cases.json")["cases"][0]
    create_wardrobe(api, cleanup, name=f"{case['wardrobe']['name']} {unique('边界')}", price=1000)
    intent = create_intent(api, cleanup, item_name=f"{case['intent']['itemName']} {unique('边界')}", price=1000)
    for item in _similar(api, intent["id"]):
        assert isinstance(item["similarity"], (int, float)) and not isinstance(item["similarity"], bool)
        assert 0.0 <= float(item["similarity"]) <= 1.0


@pytest.mark.p2
def test_similar_without_any_matches_returns_empty(api: ApiClient, cleanup, unique):
    """[TC-P2-34] AC-D-02 空结果：无可比对物品时返回 []，不报错。"""
    intent = create_intent(api, cleanup, item_name=f"ZZZ-{unique('无匹配')}-ZZZ", price=1000)
    assert _similar(api, intent["id"]) == []