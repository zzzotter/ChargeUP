"""终审 P0 回归：M-01 已撤销告警过滤、M-02 品牌主体退款配对与人工关联。"""

from __future__ import annotations

BASE = "/api/v1"
COMPANY = "广州唯品会电子商务有限公司"


def expense(client, amount, merchant="星巴克", day="2026-11-10"):
    response = client.post(
        f"{BASE}/transactions",
        json={
            "merchant": merchant,
            "amount": amount,
            "direction": "EXPENSE",
            "occurredAt": f"{day}T12:00:00+08:00",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def income(client, amount, merchant, day):
    response = client.post(
        f"{BASE}/transactions",
        json={
            "merchant": merchant,
            "amount": amount,
            "direction": "INCOME",
            "occurredAt": f"{day}T12:00:00+08:00",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def set_budget(client, amount, month="2026-11"):
    response = client.put(
        f"{BASE}/budget",
        json={"month": month, "amount": amount},
    )
    assert response.status_code == 200, response.text
    return response.json()


# ------------------------------------------------------------- M-01


def test_revoked_alerts_hidden_by_default(api_client):
    set_budget(api_client, 100000)
    expense(api_client, 115000)  # 115%，WARN + ALERT 都触发
    assert api_client.get(f"{BASE}/alerts").json()["total"] == 2

    # 提高预算到 3000：占比降到 38%，两条事件均撤销
    set_budget(api_client, 300000)
    assert api_client.get(f"{BASE}/alerts").json()["total"] == 0

    revoked = api_client.get(
        f"{BASE}/alerts", params={"includeRevoked": "true"}
    ).json()
    assert revoked["total"] == 2
    for item in revoked["items"]:
        assert item["revokedAt"] is not None


def test_unread_count_ignores_revoked(api_client):
    set_budget(api_client, 100000)
    expense(api_client, 115000)
    alerts = api_client.get(f"{BASE}/alerts").json()["items"]
    for item in alerts:
        api_client.patch(f"{BASE}/alerts/{item['id']}", json={"read": True})

    set_budget(api_client, 300000)  # 撤销全部
    active = api_client.get(f"{BASE}/alerts").json()
    assert active["total"] == 0


# ------------------------------------------------------------- M-02


def test_brand_substring_auto_match(api_client):
    original = expense(
        api_client, 73000, merchant="唯品会", day="2026-11-20"
    )
    # 公司全称、8 天后、300 元（>= 原单 1/3），品牌包含关系自动配对
    refund = income(api_client, 30000, merchant=COMPANY, day="2026-11-28")
    detail = api_client.get(f"{BASE}/transactions/{refund['id']}").json()
    assert detail["refundOfTransactionId"] == original["id"]


def test_refund_candidates_relation_label(api_client):
    expense(api_client, 73000, merchant="唯品会", day="2026-11-20")
    refund = income(api_client, 30000, merchant=COMPANY, day="2026-11-28")
    response = api_client.get(
        f"{BASE}/transactions/{refund['id']}/refund-candidates"
    )
    assert response.status_code == 200
    items = response.json()
    assert items and items[0]["relation"] == "BRAND"


def test_manual_link_and_unlink(api_client):
    original = expense(
        api_client, 73000, merchant="唯品会", day="2026-11-20"
    )
    # 超过 90 天，自动配对无法命中，走人工关联
    refund = income(api_client, 10000, merchant=COMPANY, day="2027-03-01")
    before = api_client.get(f"{BASE}/transactions/{refund['id']}").json()
    assert before["refundOfTransactionId"] is None

    linked = api_client.post(
        f"{BASE}/transactions/{refund['id']}/refund-link",
        json={"originalId": int(original["id"])},
    )
    assert linked.status_code == 200, linked.text
    assert linked.json()["refundOfTransactionId"] == original["id"]

    unlinked = api_client.delete(
        f"{BASE}/transactions/{refund['id']}/refund-link"
    )
    assert unlinked.status_code == 200, unlinked.text
    assert unlinked.json()["refundOfTransactionId"] is None


def test_normal_personal_income_not_matched(api_client):
    expense(api_client, 100000, merchant="某餐厅", day="2026-11-10")
    personal = income(api_client, 5000, merchant="王颖", day="2026-11-15")
    detail = api_client.get(
        f"{BASE}/transactions/{personal['id']}"
    ).json()
    assert detail["refundOfTransactionId"] is None
