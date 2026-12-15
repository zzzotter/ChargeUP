from __future__ import annotations

BASE = "/api/v1"


def create(client) -> dict:
    response = client.post(
        f"{BASE}/transactions",
        json={
            "merchant": "星巴克",
            "amount": 3250,
            "direction": "EXPENSE",
            "occurredAt": "2026-11-20T12:00:00+08:00",
        },
    )
    assert response.status_code == 201
    return response.json()


def test_delete_is_soft(api_client):
    created = create(api_client)

    deleted = api_client.delete(f"{BASE}/transactions/{created['id']}")
    assert deleted.status_code == 204

    assert api_client.get(f"{BASE}/transactions").json()["total"] == 0
    assert api_client.get(f"{BASE}/transactions/{created['id']}").status_code == 404

    detail = api_client.get(
        f"{BASE}/transactions/{created['id']}", params={"includeDeleted": True}
    )
    assert detail.status_code == 200
    assert detail.json()["amount"] == 3250
    assert detail.json()["deletedAt"] is not None


def test_hard_delete_is_forbidden(api_client):
    created = create(api_client)
    response = api_client.delete(f"{BASE}/transactions/{created['id']}", params={"hard": True})
    assert response.status_code == 405
    assert response.json()["code"] == "HARD_DELETE_FORBIDDEN"


def test_delete_twice_returns_404(api_client):
    created = create(api_client)
    assert api_client.delete(f"{BASE}/transactions/{created['id']}").status_code == 204
    assert api_client.delete(f"{BASE}/transactions/{created['id']}").status_code == 404


def test_restore(api_client):
    created = create(api_client)
    api_client.delete(f"{BASE}/transactions/{created['id']}")

    restored = api_client.post(f"{BASE}/transactions/{created['id']}/restore")
    assert restored.status_code == 200
    assert restored.json()["deletedAt"] is None
    assert api_client.get(f"{BASE}/transactions").json()["total"] == 1


def test_batch_soft_delete(api_client):
    created = [create(api_client) for _ in range(3)]
    ids = [item["id"] for item in created]

    response = api_client.post(
        f"{BASE}/transactions/batch-soft-delete",
        json={"ids": ids[:2] + ["999999"]},
    )
    assert response.status_code == 200
    # 不存在的 id 不计入处理数
    assert response.json() == {"deleted": 2}
    assert api_client.get(f"{BASE}/transactions").json()["total"] == 1

    # 已删除的 id 重复提交：不再计数，也没有物理删除
    again = api_client.post(f"{BASE}/transactions/batch-soft-delete", json={"ids": ids[:2]})
    assert again.json() == {"deleted": 0}

    # 回收站可恢复（BE-03 要求保留恢复能力）
    restored = api_client.post(f"{BASE}/transactions/{ids[0]}/restore")
    assert restored.status_code == 200
    assert api_client.get(f"{BASE}/transactions").json()["total"] == 2

    # 仍是软删除：includeDeleted 能查到 deletedAt
    detail = api_client.get(
        f"{BASE}/transactions/{ids[1]}", params={"includeDeleted": True}
    )
    assert detail.json()["deletedAt"] is not None


def test_batch_soft_delete_rejects_empty_ids(api_client):
    response = api_client.post(f"{BASE}/transactions/batch-soft-delete", json={"ids": []})
    assert response.status_code == 422


def test_soft_deleted_excluded_from_statistics(api_client):
    created = create(api_client)
    before = api_client.get(f"{BASE}/stats/summary", params={"month": "2026-11"}).json()
    assert before["totalExpense"] == 3250

    api_client.delete(f"{BASE}/transactions/{created['id']}")
    after = api_client.get(f"{BASE}/stats/summary", params={"month": "2026-11"}).json()
    assert after["totalExpense"] == 0


# ---------------------------------------------------------- BE-03 批量软删除


def test_batch_soft_delete_ignores_missing_and_already_deleted(api_client):
    first = create(api_client)
    second = create(api_client)
    third = create(api_client)
    api_client.delete(f"{BASE}/transactions/{third['id']}")

    response = api_client.post(
        f"{BASE}/transactions/batch-soft-delete",
        json={"ids": [int(first["id"]), int(second["id"]), int(third["id"]), 999999]},
    )
    assert response.status_code == 200
    assert response.json() == {"deleted": 2}

    assert api_client.get(f"{BASE}/transactions").json()["total"] == 0
    # 记录仍在且可恢复，未发生物理删除
    for item in (first, second, third):
        detail = api_client.get(
            f"{BASE}/transactions/{item['id']}", params={"includeDeleted": True}
        )
        assert detail.status_code == 200
        assert detail.json()["deletedAt"] is not None

    restored = api_client.post(f"{BASE}/transactions/{first['id']}/restore")
    assert restored.status_code == 200
    assert api_client.get(f"{BASE}/transactions").json()["total"] == 1

    # 已恢复后可再次批量软删除
    again = api_client.post(
        f"{BASE}/transactions/batch-soft-delete", json={"ids": [int(first["id"])]}
    )
    assert again.json() == {"deleted": 1}


def test_batch_soft_delete_rejects_empty_ids(api_client):
    response = api_client.post(f"{BASE}/transactions/batch-soft-delete", json={"ids": []})
    assert response.status_code == 422
