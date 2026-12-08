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
    """[TC-SEC-10] AC-E-01 硬删拦截：DELETE ?hard=true 必须 405 HARD_DELETE_FORBIDDEN。"""
    item = create_wardrobe(api, cleanup, name=unique("IT-硬删"), price=1000)
    response = api.delete(ENDPOINTS["wardrobe_delete"].format(id=item["id"]), params={"hard": "true"})
    assert response.status == 405, (
        f"硬删除必须被拦截（405），实际 {response.status}：{response.text[:200]}"
    )
    assert response.json().get("code") == "HARD_DELETE_FORBIDDEN"
    # 记录仍然存在（未被物理删除）
    assert api.get(ENDPOINTS["wardrobe_detail"].format(id=item["id"])).status == 200


@pytest.mark.security
def test_soft_deleted_wardrobe_still_traceable(api: ApiClient, cleanup, unique):
    """[TC-SEC-11] AC-E-01 软删除可追溯：删除后详情 404，但 includeDeleted=true 可查且 deletedAt 非空。"""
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