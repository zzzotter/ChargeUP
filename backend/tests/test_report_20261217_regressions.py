"""《ChargeUP 后端测评报告（20261217）》问题回归测试。

覆盖：S1 退款自动配对收紧、S2 退款关联持久化/可取消、G1 图片结构校验
（见 test_api_wardrobe_image.py）、G2 截图 clientId 幂等、G3/O4 超额退款与编辑提示、
G4 数组校验文案、O1 趋势单次加载、O2 账期实际起止日期。
"""

from __future__ import annotations

BASE = "/api/v1"


def create_txn(
    client,
    merchant: str,
    amount: int,
    direction: str = "EXPENSE",
    occurred_at: str = "2026-11-10T12:00:00+08:00",
    **extra,
):
    payload = {
        "merchant": merchant,
        "amount": amount,
        "direction": direction,
        "occurredAt": occurred_at,
        **extra,
    }
    response = client.post(f"{BASE}/transactions", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def summary(client, month: str) -> dict:
    response = client.get(f"{BASE}/stats/summary", params={"month": month})
    assert response.status_code == 200, response.text
    return response.json()


# ------------------------------------------------------------------ S1


def test_s1_same_merchant_small_income_is_not_refund(api_client):
    expense = create_txn(
        api_client, "星巴克", 10000, occurred_at="2026-12-01T12:00:00+08:00"
    )
    income = create_txn(
        api_client,
        "星巴克",
        2000,
        direction="INCOME",
        occurred_at="2026-12-02T12:00:00+08:00",
    )

    assert income["refundOfTransactionId"] is None
    assert income["status"] != "refund"
    detail = api_client.get(f"{BASE}/transactions/{income['id']}").json()
    assert detail["refundOfTransactionId"] is None

    body = summary(api_client, "2026-12")
    assert body["totalExpense"] == 10000
    assert body["totalIncome"] == 2000
    assert body["actualExpense"] == 10000
    assert body["refundIncomeCount"] == 0
    assert expense["direction"] == "EXPENSE"


def test_s1_long_delay_same_merchant_income_is_not_refund(api_client):
    create_txn(
        api_client, "星巴克", 15000, occurred_at="2026-01-01T12:00:00+08:00"
    )
    income = create_txn(
        api_client,
        "星巴克咖啡",
        15000,
        direction="INCOME",
        occurred_at="2026-11-01T12:00:00+08:00",
    )

    assert income["refundOfTransactionId"] is None
    january = summary(api_client, "2026-01")
    assert january["actualExpense"] == 15000
    assert january["refundIncomeCount"] == 0
    november = summary(api_client, "2026-11")
    assert november["actualExpense"] == 0
    assert november["refundIncomeCount"] == 0


# --------------------------------------------------------------- S2


def test_s2_manual_refund_link_is_persisted_and_visible_in_ledger(api_client):
    expense = create_txn(
        api_client, "淘宝", 30000, occurred_at="2026-11-05T12:00:00+08:00"
    )
    income = create_txn(
        api_client,
        "淘宝",
        30000,
        direction="INCOME",
        occurred_at="2026-11-06T12:00:00+08:00",
    )

    # 新建响应即带持久化关联，账本与统计口径一致
    assert income["refundOfTransactionId"] == expense["id"]
    assert income["status"] == "refund"
    detail = api_client.get(f"{BASE}/transactions/{income['id']}").json()
    assert detail["refundOfTransactionId"] == expense["id"]
    assert detail["status"] == "refund"

    listed = api_client.get(f"{BASE}/transactions").json()["items"]
    row = next(item for item in listed if item["id"] == income["id"])
    assert row["refundOfTransactionId"] == expense["id"]
    assert row["status"] == "refund"

    body = summary(api_client, "2026-11")
    assert body["actualExpense"] == 0
    assert body["refundIncomeCount"] == 1


def test_s2_refund_link_can_be_cancelled_and_restored(api_client):
    expense = create_txn(
        api_client, "淘宝", 30000, occurred_at="2026-11-05T12:00:00+08:00"
    )
    income = create_txn(
        api_client,
        "淘宝",
        30000,
        direction="INCOME",
        occurred_at="2026-11-06T12:00:00+08:00",
    )
    assert income["refundOfTransactionId"] == expense["id"]

    cleared = api_client.patch(
        f"{BASE}/transactions/{income['id']}", json={"clearRefundLink": True}
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["refundOfTransactionId"] is None
    body = summary(api_client, "2026-11")
    assert body["actualExpense"] == 30000
    assert body["refundIncomeCount"] == 0

    # 显式 null 同样可取消，人工重新关联后恢复
    linked = api_client.patch(
        f"{BASE}/transactions/{income['id']}",
        json={"refundOfTransactionId": int(expense["id"])},
    )
    assert linked.status_code == 200, linked.text
    assert linked.json()["refundOfTransactionId"] == expense["id"]
    assert summary(api_client, "2026-11")["actualExpense"] == 0

    cleared_null = api_client.patch(
        f"{BASE}/transactions/{income['id']}", json={"refundOfTransactionId": None}
    )
    assert cleared_null.status_code == 200, cleared_null.text
    assert cleared_null.json()["refundOfTransactionId"] is None
    assert summary(api_client, "2026-11")["refundIncomeCount"] == 0


# ---------------------------------------------------------- G3 / O4


def test_g3_over_refund_is_exposed_and_survives_original_edit(api_client):
    expense = create_txn(
        api_client, "唯品会", 10000, occurred_at="2026-11-01T12:00:00+08:00"
    )
    first = create_txn(
        api_client,
        "唯品会",
        6000,
        direction="INCOME",
        occurred_at="2026-11-02T12:00:00+08:00",
    )
    second = create_txn(
        api_client,
        "唯品会",
        6000,
        direction="INCOME",
        occurred_at="2026-11-03T12:00:00+08:00",
    )

    assert first["refundOfTransactionId"] == expense["id"]
    assert second["refundOfTransactionId"] is None
    body = summary(api_client, "2026-11")
    assert body["actualExpense"] == 4000
    assert body["refundIncomeCount"] == 1
    # 第二笔退款超过剩余可退额：显式提示超额，而非静默忽略
    assert body["refundExcessAmount"] == 2000
    assert body["refundExcessCount"] == 1
    assert body["warnings"]
    assert "退款超过原单" in body["warnings"][0]

    # 编辑原单金额变小：退款关联不应静默消失，并给出超额提示（O4）
    edited = api_client.patch(
        f"{BASE}/transactions/{expense['id']}", json={"amount": 100}
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["warnings"]
    assert "退款超过原单" in edited.json()["warnings"][0]

    detail = api_client.get(f"{BASE}/transactions/{first['id']}").json()
    assert detail["refundOfTransactionId"] == expense["id"]
    assert detail["status"] == "refund"
    body = summary(api_client, "2026-11")
    assert body["refundIncomeCount"] == 1
    assert body["actualExpense"] == 0
    assert body["refundExcessAmount"] == 5900
    assert body["warnings"]


# ------------------------------------------------------------------ G2


def test_g2_screenshot_client_id_is_idempotent(api_client):
    payload = {
        "rows": [
            {
                "clientId": "c1",
                "merchant": "全家便利店",
                "amount": 1200,
                "occurredAt": "2026-11-22T20:00:00+08:00",
            }
        ]
    }
    first = api_client.post(f"{BASE}/imports/screenshot-candidates", json=payload)
    assert first.status_code == 200
    assert first.json()["created"] == 1
    assert first.json()["skipped"] == 0

    retry = api_client.post(f"{BASE}/imports/screenshot-candidates", json=payload)
    assert retry.status_code == 200
    assert retry.json()["created"] == 0
    assert retry.json()["skipped"] == 1

    listed = api_client.get(f"{BASE}/transactions").json()
    assert listed["total"] == 1
    assert listed["items"][0]["externalId"] == "SCR-c1"

    # 同一批内重复 clientId 也只落一条
    duplicate_in_batch = {
        "rows": [
            {
                "clientId": "c2",
                "merchant": "全家便利店",
                "amount": 1500,
                "occurredAt": "2026-11-22T21:00:00+08:00",
            },
            {
                "clientId": "c2",
                "merchant": "全家便利店",
                "amount": 1500,
                "occurredAt": "2026-11-22T21:00:00+08:00",
            },
        ]
    }
    batch = api_client.post(
        f"{BASE}/imports/screenshot-candidates", json=duplicate_in_batch
    )
    assert batch.json()["created"] == 1
    assert batch.json()["skipped"] == 1
    assert api_client.get(f"{BASE}/transactions").json()["total"] == 2


# ------------------------------------------------------------------ G4


def test_g4_array_length_messages_use_item_units(api_client):
    empty = api_client.post(
        f"{BASE}/transactions/batch-soft-delete", json={"ids": []}
    )
    assert empty.status_code == 422
    empty_errors = empty.json()["details"]["errors"]
    assert any(error["msg"] == "至少 1 条" for error in empty_errors)
    assert all("字符" not in error["msg"] for error in empty_errors)

    too_many = api_client.post(
        f"{BASE}/transactions/batch-soft-delete", json={"ids": list(range(1, 502))}
    )
    assert too_many.status_code == 422
    assert any(
        error["msg"] == "最多 500 条"
        for error in too_many.json()["details"]["errors"]
    )

    reclassify = api_client.post(
        f"{BASE}/transactions/reclassify",
        json={"transactionIds": list(range(501))},
    )
    assert reclassify.status_code == 422
    assert any(
        error["msg"] == "最多 500 条"
        for error in reclassify.json()["details"]["errors"]
    )

    # 字符串长度提示继续使用「字符」
    long_merchant = api_client.post(
        f"{BASE}/transactions",
        json={
            "merchant": "商" * 256,
            "amount": 100,
            "direction": "EXPENSE",
            "occurredAt": "2026-11-20T12:00:00+08:00",
        },
    )
    assert long_merchant.status_code == 422
    assert any(
        error["msg"] == "长度不能超过 255 个字符"
        for error in long_merchant.json()["details"]["errors"]
    )


# ---------------------------------------------------------- O1 / O2


def test_o2_summary_exposes_actual_period_range(api_client):
    changed = api_client.patch(
        f"{BASE}/settings", json={"billingCycleStartDay": 15}
    )
    assert changed.status_code == 200

    create_txn(
        api_client,
        "星巴克",
        1200,
        occurred_at="2026-12-20T12:00:00+08:00",
    )
    body = summary(api_client, "2026-12")
    assert body["periodStart"] == "2026-12-15"
    assert body["periodEnd"] == "2027-01-14"
    assert body["totalExpense"] == 1200

    # 默认起始日 1 等价自然月
    api_client.patch(f"{BASE}/settings", json={"billingCycleStartDay": 1})
    natural = summary(api_client, "2026-12")
    assert natural["periodStart"] == "2026-12-01"
    assert natural["periodEnd"] == "2026-12-31"


def test_o1_trend_matches_monthly_values(api_client):
    create_txn(api_client, "淘宝", 5000, occurred_at="2026-10-05T12:00:00+08:00")
    create_txn(api_client, "淘宝", 7000, occurred_at="2026-11-05T12:00:00+08:00")
    create_txn(api_client, "淘宝", 3000, occurred_at="2026-12-05T12:00:00+08:00")

    trend = api_client.get(
        f"{BASE}/stats/monthly", params={"months": 3, "month": "2026-12"}
    ).json()
    assert [(point["month"], point["expense"]) for point in trend] == [
        ("2026-10", 5000),
        ("2026-11", 7000),
        ("2026-12", 3000),
    ]
