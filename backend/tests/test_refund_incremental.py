"""O-R1 回归：退款配对的候选索引与写入路径增量关联。"""

from __future__ import annotations

from app.infrastructure.repositories import SqlAlchemyTransactionRepository

BASE = "/api/v1"


def create_txn(client, merchant, amount, direction="EXPENSE", occurred_at="2026-11-10T12:00:00+08:00"):
    response = client.post(
        f"{BASE}/transactions",
        json={
            "merchant": merchant,
            "amount": amount,
            "direction": direction,
            "occurredAt": occurred_at,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def get_txn(client, transaction_id):
    response = client.get(f"{BASE}/transactions/{transaction_id}")
    assert response.status_code == 200, response.text
    return response.json()


def test_delete_expense_relinks_refund_to_other_candidate(api_client):
    first = create_txn(api_client, "星巴克", 5000, occurred_at="2026-11-01T12:00:00+08:00")
    second = create_txn(api_client, "星巴克", 5000, occurred_at="2026-11-01T12:00:00+08:00")
    income = create_txn(
        api_client,
        "星巴克",
        5000,
        direction="INCOME",
        occurred_at="2026-11-02T12:00:00+08:00",
    )
    assert income["refundOfTransactionId"] == first["id"]

    deleted = api_client.delete(f"{BASE}/transactions/{first['id']}")
    assert deleted.status_code == 204, deleted.text
    assert get_txn(api_client, income["id"])["refundOfTransactionId"] == second["id"]


def test_delete_linked_income_frees_capacity_for_unlinked_income(api_client):
    expense = create_txn(api_client, "唯品会", 10000, occurred_at="2026-11-01T12:00:00+08:00")
    first = create_txn(
        api_client,
        "唯品会",
        10000,
        direction="INCOME",
        occurred_at="2026-11-02T12:00:00+08:00",
    )
    second = create_txn(
        api_client,
        "唯品会",
        10000,
        direction="INCOME",
        occurred_at="2026-11-03T12:00:00+08:00",
    )
    assert first["refundOfTransactionId"] == expense["id"]
    assert second["refundOfTransactionId"] is None

    deleted = api_client.delete(f"{BASE}/transactions/{first['id']}")
    assert deleted.status_code == 204, deleted.text
    assert get_txn(api_client, second["id"])["refundOfTransactionId"] == expense["id"]

    restored = api_client.post(f"{BASE}/transactions/{first['id']}/restore")
    assert restored.status_code == 200, restored.text
    # 恢复后仍尊重已持久化的关联（与全量重算语义一致）
    assert restored.json()["refundOfTransactionId"] == expense["id"]
    assert get_txn(api_client, second["id"])["refundOfTransactionId"] == expense["id"]


def test_edit_income_and_expense_can_enable_pairing(api_client):
    expense = create_txn(api_client, "咖啡", 10000, occurred_at="2026-11-01T12:00:00+08:00")
    income = create_txn(
        api_client,
        "工资",
        2000,
        direction="INCOME",
        occurred_at="2026-11-02T12:00:00+08:00",
    )
    assert income["refundOfTransactionId"] is None

    # 收入改商户后命中同商户，但 2000 低于 1/3 仍不配对
    patched_income = api_client.patch(
        f"{BASE}/transactions/{income['id']}", json={"merchant": "咖啡"}
    )
    assert patched_income.status_code == 200, patched_income.text
    assert patched_income.json()["refundOfTransactionId"] is None

    # 原单金额改为 4000 后 2000 达到 1/3，自动建立关联
    patched_expense = api_client.patch(
        f"{BASE}/transactions/{expense['id']}", json={"amount": 4000}
    )
    assert patched_expense.status_code == 200, patched_expense.text
    assert get_txn(api_client, income["id"])["refundOfTransactionId"] == expense["id"]


def test_edit_expense_merchant_clears_auto_link_only_when_target_invalid(api_client):
    expense = create_txn(api_client, "星巴克", 3000, occurred_at="2026-11-01T12:00:00+08:00")
    income = create_txn(
        api_client,
        "星巴克",
        3000,
        direction="INCOME",
        occurred_at="2026-11-02T12:00:00+08:00",
    )
    assert income["refundOfTransactionId"] == expense["id"]

    # 修改原单商户不破坏已存在的显式/自动关联（历史关联被信任）
    patched = api_client.patch(
        f"{BASE}/transactions/{expense['id']}", json={"merchant": "瑞幸"}
    )
    assert patched.status_code == 200, patched.text
    assert get_txn(api_client, income["id"])["refundOfTransactionId"] == expense["id"]


def test_write_endpoints_do_not_scan_full_ledger(api_client, monkeypatch):
    calls: list[int] = []
    original = SqlAlchemyTransactionRepository.list_all

    def spy(self, *args, **kwargs):
        calls.append(1)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(SqlAlchemyTransactionRepository, "list_all", spy)

    expense = create_txn(api_client, "淘宝", 5000, occurred_at="2026-11-05T12:00:00+08:00")
    income = create_txn(
        api_client,
        "淘宝",
        5000,
        direction="INCOME",
        occurred_at="2026-11-06T12:00:00+08:00",
    )
    assert income["refundOfTransactionId"] == expense["id"]

    patched = api_client.patch(
        f"{BASE}/transactions/{income['id']}", json={"clearRefundLink": True}
    )
    assert patched.status_code == 200, patched.text
    assert get_txn(api_client, income["id"])["refundOfTransactionId"] is None

    edited = api_client.patch(
        f"{BASE}/transactions/{expense['id']}", json={"amount": 4000}
    )
    assert edited.status_code == 200, edited.text

    deleted = api_client.delete(f"{BASE}/transactions/{income['id']}")
    assert deleted.status_code == 204, deleted.text
    restored = api_client.post(f"{BASE}/transactions/{income['id']}/restore")
    assert restored.status_code == 200, restored.text

    assert calls == []
