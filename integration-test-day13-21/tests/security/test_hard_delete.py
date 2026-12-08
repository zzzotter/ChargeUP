"""[TC-SEC-10..12] 财务记录禁止物理删除（AC-E-01，全局底线）。

P1 物品档案同样带 deletedAt，删除必须是软删除；P2 意图契约未定义删除端点，
因此断言“不存在硬删除入口”。
"""

from __future__ import annotations

import pytest

from itlib.contract import ENDPOINTS
from itlib.factories import create_intent, create_wardrobe
from itlib.http import ApiClient

pytestmark = pytest.mark.security


@pytest.mark.security
def test_hard_delete_wardrobe_forbidden(api: ApiClient, cleanup, unique):
    """[TC-SEC-10] AC-E-01 禁止物理删除：P1 的 ?hard=true 必须 405 或仍按软删除处理。

    冻结契约 §7.2 对 P1 只定义“软删除”，未定义 hard 参数（缺口 B-05）：
    - 405：显式拦截，符合财务底线；
    - 204：忽略 hard 并软删，同样不允许物理删除；此时必须列表不可见、详情 404。
    """
    item = create_wardrobe(api, cleanup, name=unique("IT-硬删"), price=1000)
    response = api.delete(ENDPOINTS["wardrobe_delete"].format(id=item["id"]), params={"hard": "true"})

    if response.status == 405:
        assert response.json().get("code") == "HARD_DELETE_FORBIDDEN"
        return

    assert response.status == 204, (
        f"hard=true 应 405（拦截）或 204（软删），实际 {response.status}：{response.text[:200]}"
    )
    assert api.get(ENDPOINTS["wardrobe_detail"].format(id=item["id"])).status == 404, "软删后详情必须 404"
    listing = api.get(ENDPOINTS["wardrobe_list"], params={"q": item["name"]}).json()
    assert all(row["id"] != item["id"] for row in listing["items"]), "软删后列表不得可见"


@pytest.mark.security
def test_soft_deleted_wardrobe_still_traceable(api: ApiClient, cleanup, unique):
    """[TC-SEC-11] AC-E-01 软删除可追溯：删除后详情 404；若实现提供 includeDeleted 审计视图，必须返回 deletedAt。"""
    item = create_wardrobe(api, cleanup, name=unique("IT-可追溯"), price=1000)
    assert api.delete(ENDPOINTS["wardrobe_delete"].format(id=item["id"])).status == 204

    audit = api.get(ENDPOINTS["wardrobe_detail"].format(id=item["id"]), params={"includeDeleted": "true"})
    if audit.status == 200:
        assert audit.json().get("deletedAt"), "审计视图应返回 deletedAt"
    else:
        assert audit.status == 404, f"审计查询应 200 或 404，实际 {audit.status}"


@pytest.mark.security
def test_intent_has_no_delete_endpoint(api: ApiClient, cleanup, unique):
    """[TC-SEC-12] AC-E-01 无硬删入口：购买意图不提供 DELETE（错误记录只能保留）。"""
    intent = create_intent(api, cleanup, item_name=unique("IT-意图删除"), price=1000)
    response = api.delete(ENDPOINTS["intent_detail"].format(id=intent["id"]))
    assert response.status in (404, 405), (
        f"意图不应提供删除入口（404/405），实际 {response.status}：{response.text[:200]}"
    )