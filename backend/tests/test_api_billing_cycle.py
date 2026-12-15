"""BE-06：账单起始日（1–28）改变账期边界，统计/列表/预算共用同一口径。"""

from __future__ import annotations

BASE = "/api/v1"


def add_expense(client, occurred_at: str, amount: int) -> None:
    response = client.post(
        f"{BASE}/transactions",
        json={
            "merchant": "测试商户",
            "amount": amount,
            "direction": "EXPENSE",
            "occurredAt": occurred_at,
        },
    )
    assert response.status_code == 201


def total_expense(client, month: str) -> int:
    return client.get(f"{BASE}/stats/summary", params={"month": month}).json()["totalExpense"]


def test_default_start_day_keeps_natural_month(api_client):
    add_expense(api_client, "2026-11-01T00:00:00+08:00", 1000)
    add_expense(api_client, "2026-11-30T23:59:00+08:00", 2000)

    assert total_expense(api_client, "2026-11") == 3000
    assert total_expense(api_client, "2026-12") == 0


def test_start_day_moves_boundaries(api_client):
    patched = api_client.patch(f"{BASE}/settings", json={"billingCycleStartDay": 15})
    assert patched.json()["billingCycleStartDay"] == 15

    # 11-05 还没到 11 月的起始日 → 属于 10 月账期（[10-15, 11-15)）
    add_expense(api_client, "2026-11-05T12:00:00+08:00", 1000)
    # 11-20 属于 11 月账期（[11-15, 12-15)）
    add_expense(api_client, "2026-11-20T12:00:00+08:00", 2000)

    assert total_expense(api_client, "2026-10") == 1000
    assert total_expense(api_client, "2026-11") == 2000
    assert total_expense(api_client, "2026-12") == 0

    # 账本列表的 month 过滤与统计同一边界
    listing = api_client.get(f"{BASE}/transactions", params={"month": "2026-11"}).json()
    assert listing["total"] == 1
    assert listing["items"][0]["amount"] == 2000


def test_start_day_is_rejected_out_of_range(api_client):
    assert api_client.patch(f"{BASE}/settings", json={"billingCycleStartDay": 0}).status_code == 422
    assert api_client.patch(f"{BASE}/settings", json={"billingCycleStartDay": 29}).status_code == 422