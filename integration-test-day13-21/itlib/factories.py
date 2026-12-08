"""实体工厂：统一创建/清理与“端点未实现 → skip”的探测。

用例只关心业务断言，不重复写“创建-判断 201-注册清理-跳过”。
"""

from __future__ import annotations

from typing import Any, Callable

import pytest

from itlib.contract import ENDPOINTS
from itlib.http import ApiClient, Response


def _assert_created(response: Response, what: str) -> dict[str, Any]:
    assert response.status == 201, (
        f"创建{what}期望 201，实际 {response.status}：{response.text[:400]}"
    )
    body = response.json()
    assert isinstance(body, dict), f"创建{what}应返回对象，实际 {type(body).__name__}"
    return body


def create_wardrobe(
    api: ApiClient,
    cleanup: list[Callable[[], Any]],
    *,
    name: str,
    price: int,
    purchased_at: str = "2026-05-01",
    first_worn_at: str | None = None,
    image_hash: str | None = None,
    category_id: str | None = None,
) -> dict[str, Any]:
    """创建物品档案；端点未实现时 skip（第 13 天交付）。"""
    response = api.post(
        ENDPOINTS["wardrobe_create"],
        json={
            "name": name,
            "price": price,
            "purchasedAt": purchased_at,
            "firstWornAt": first_worn_at,
            "imageHash": image_hash,
            "categoryId": category_id,
        },
    )
    if response.missing:
        pytest.skip(f"物品档案端点未实现：POST {ENDPOINTS['wardrobe_create']}（第 13 天交付）")
    item = _assert_created(response, "物品档案")
    item_id = item.get("id")
    if item_id:
        cleanup.append(lambda: api.delete(ENDPOINTS["wardrobe_delete"].format(id=item_id)))
    return item


def create_intent(
    api: ApiClient,
    cleanup: list[Callable[[], Any]],
    *,
    item_name: str,
    price: int,
    reason: str | None = None,
    image_url: str | None = None,
    link: str | None = None,
) -> dict[str, Any]:
    """创建购买意图；端点未实现时 skip（第 15 天交付）。"""
    response = api.post(
        ENDPOINTS["intent_create"],
        json={"itemName": item_name, "price": price, "reason": reason, "imageUrl": image_url, "link": link},
    )
    if response.missing:
        pytest.skip(f"购买意图端点未实现：POST {ENDPOINTS['intent_create']}（第 15 天交付）")
    intent = _assert_created(response, "购买意图")
    # 契约未定义删除意图的端点，清理由数据库重置负责；此处只登记空操作以统一接口
    cleanup.append(lambda: None)
    return intent


def get_intent(api: ApiClient, intent_id: str) -> dict[str, Any]:
    response = api.get(ENDPOINTS["intent_detail"].format(id=intent_id))
    assert response.status == 200, f"读取意图失败：{response.status} {response.text[:300]}"
    return response.json()


def ensure_cooling(api: ApiClient, intent_id: str) -> dict[str, Any]:
    """把意图推进到 COOLING_DOWN。

    冻结契约 §7.2 未定义“进入冷静期”的触发器，这里按最可能的顺序探测：
    已冷却 → persuasion → similar。仍无法进入则 skip 并指向 docs/03-contract-gaps.md。
    """
    intent = get_intent(api, intent_id)
    if intent.get("status") == "COOLING_DOWN":
        return intent

    for name, path in (
        ("persuasion", ENDPOINTS["intent_persuasion"]),
        ("similar", ENDPOINTS["intent_similar"]),
    ):
        response = api.post(path.format(id=intent_id), json={"persona": "DIRECT"} if name == "persuasion" else {})
        if response.missing:
            continue
        intent = get_intent(api, intent_id)
        if intent.get("status") == "COOLING_DOWN":
            return intent

    pytest.skip(
        "契约缺口：§7.2 未定义进入 COOLING_DOWN 的触发器（persuasion/similar 均未触发）；"
        "见 docs/03-contract-gaps.md #2"
    )