"""[TC-E2E-10] 第 20 天 P1 主路径：建档 → 日均成本 → 列表 → 软删除。

对应验收项：AC-C-01、AC-C-02、AC-E-01、AC-F-09。
"""

from __future__ import annotations

import pytest

from itlib.contract import ENDPOINTS
from itlib.factories import create_wardrobe
from itlib.http import ApiClient
from itlib.validators import assert_money

pytestmark = pytest.mark.e2e


@pytest.mark.e2e
def test_p1_main_flow(api: ApiClient, cleanup, unique):
    """[TC-E2E-10] AC-C-01/AC-C-02 P1 主路径：建档→详情→列表→删除全链路可用。"""
    name = unique("IT-E2E-物品")
    item = create_wardrobe(
        api,
        cleanup,
        name=name,
        price=69900,
        purchased_at="2026-01-10",
        first_worn_at="2026-01-12",
        image_hash="sha256:e2e0e2e0e2e0e2e0e2e0e2e0e2e0e2e0",
    )
    item_id = item["id"]

    detail = api.get(ENDPOINTS["wardrobe_detail"].format(id=item_id))
    assert detail.status == 200, detail.text[:200]
    body = detail.json()
    assert_money(body["dailyCost"], "dailyCost")
    assert body["daysSince"] >= 1

    listing = api.get(ENDPOINTS["wardrobe_list"], params={"q": name})
    assert listing.status == 200
    assert any(row["id"] == item_id for row in listing.json()["items"]), "列表未包含刚建档的物品"

    assert api.delete(ENDPOINTS["wardrobe_delete"].format(id=item_id)).status == 204
    after = api.get(ENDPOINTS["wardrobe_list"], params={"q": name}).json()
    assert all(row["id"] != item_id for row in after["items"]), "删除后列表仍可见"