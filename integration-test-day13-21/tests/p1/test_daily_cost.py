"""[TC-P1-10..15] 日均成本与首穿边界（第 14 天）。

公式（SRS F-P1-02）：dailyCost = price / max(1, daysSince(firstWornAt))。
用例只断言**公式一致性**与兜底行为，不写死具体天数，避免跨日失效。
对应验收项：AC-C-02、AC-A-06。
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from itlib.contract import ENDPOINTS
from itlib.factories import create_wardrobe
from itlib.http import ApiClient
from itlib.validators import assert_money

pytestmark = pytest.mark.p1


def _days_since(value: str) -> int:
    day = date.fromisoformat(value[:10])
    return (date.today() - day).days


def _assert_daily_cost_consistent(item: dict) -> None:
    price = assert_money(item["price"], "price")
    daily = assert_money(item["dailyCost"], "dailyCost")
    days = item["daysSince"]
    assert isinstance(days, int) and not isinstance(days, bool), "daysSince 必须是整数"
    assert days >= 0, f"daysSince 不得为负：{days}"

    effective_days = max(1, days)
    expected = price / effective_days
    assert abs(daily - expected) <= 1, (
        f"dailyCost 与公式不一致：price={price}, daysSince={days}, dailyCost={daily}, 期望≈{expected:.2f}"
    )


@pytest.mark.p1
@pytest.mark.parametrize("offset_days", [None, 0, 1, 30, 365])
def test_daily_cost_formula_consistency(api: ApiClient, cleanup, unique, offset_days):
    """[TC-P1-10] AC-C-02 公式：各首穿时长下 dailyCost 均满足 price/max(1,daysSince)。"""
    purchased = (date.today() - timedelta(days=(offset_days or 0) + 1)).isoformat()
    first_worn = None if offset_days is None else (date.today() - timedelta(days=offset_days)).isoformat()
    item = create_wardrobe(
        api,
        cleanup,
        name=unique(f"IT-日均-{offset_days}"),
        price=36500,
        purchased_at=purchased,
        first_worn_at=first_worn,
    )
    _assert_daily_cost_consistent(item)


@pytest.mark.p1
def test_missing_first_worn_does_not_error(api: ApiClient, cleanup, unique):
    """[TC-P1-11] AC-C-02 首穿缺失：不报错且有兜底（daysSince>=1 或 dailyCost=price）。"""
    item = create_wardrobe(api, cleanup, name=unique("IT-首穿缺失"), price=10000, first_worn_at=None)
    assert item["firstWornAt"] is None
    assert item["dailyCost"] > 0, "首穿缺失时 dailyCost 不得为 0/负"
    _assert_daily_cost_consistent(item)


@pytest.mark.p1
def test_same_day_first_worn_uses_day_one(api: ApiClient, cleanup, unique):
    """[TC-P1-12] AC-C-02 边界：首穿当天 max(1, 0) 兜底为 1 天。"""
    today = date.today().isoformat()
    item = create_wardrobe(
        api, cleanup, name=unique("IT-首穿当天"), price=8888, purchased_at=today, first_worn_at=today
    )
    assert item["dailyCost"] == 8888, f"首穿当天 dailyCost 应等于价格（除以 1），实际 {item['dailyCost']}"


@pytest.mark.p1
def test_daily_cost_never_exceeds_price(api: ApiClient, cleanup, unique):
    """[TC-P1-13] AC-C-02 合理性：dailyCost 不得超过 price，且为整数分。"""
    item = create_wardrobe(api, cleanup, name=unique("IT-上限"), price=5000, first_worn_at=None)
    assert_money(item["dailyCost"], "dailyCost")
    assert item["dailyCost"] <= item["price"], f"dailyCost {item['dailyCost']} > price {item['price']}"


@pytest.mark.p1
def test_sort_by_daily_cost(api: ApiClient, cleanup, unique):
    """[TC-P1-14] AC-C-02 排序：sort=-dailyCost 返回降序（日均成本高→低）。"""
    token = unique("IT-日均排序")
    create_wardrobe(api, cleanup, name=f"{token}-便宜", price=1000, first_worn_at=None)
    create_wardrobe(api, cleanup, name=f"{token}-贵", price=100000, first_worn_at=None)
    response = api.get(ENDPOINTS["wardrobe_list"], params={"q": token, "sort": "-dailyCost", "pageSize": 10})
    assert response.status == 200, response.text[:200]
    values = [item["dailyCost"] for item in response.json()["items"]]
    assert values == sorted(values, reverse=True), f"dailyCost 未降序：{values}"


@pytest.mark.p1
def test_daily_cost_updates_after_first_worn_change(api: ApiClient, cleanup, unique):
    """[TC-P1-15] AC-C-02 联动：修改首穿日期后 dailyCost 重新计算。"""
    item = create_wardrobe(api, cleanup, name=unique("IT-联动"), price=36500, first_worn_at=None)
    before = item["dailyCost"]
    response = api.patch(
        ENDPOINTS["wardrobe_patch"].format(id=item["id"]),
        json={"firstWornAt": (date.today() - timedelta(days=365)).isoformat()},
    )
    assert response.status == 200, response.text[:200]
    after = response.json()
    assert after["dailyCost"] < before, f"首穿改为一年前后日均成本应下降：{before} -> {after['dailyCost']}"
    _assert_daily_cost_consistent(after)