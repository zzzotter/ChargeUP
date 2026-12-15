from __future__ import annotations

BASE = "/api/v1"


def create_txn(client, category_id: int | None = None) -> dict:
    payload = {
        "merchant": "未知商户",
        "amount": 1200,
        "direction": "EXPENSE",
        "occurredAt": "2026-11-21T12:00:00+08:00",
    }
    if category_id is not None:
        payload["categoryId"] = category_id
    response = client.post(f"{BASE}/transactions", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


# ------------------------------------------------------------- 分类 CRUD


def test_category_crud(api_client):
    created = api_client.post(
        f"{BASE}/categories",
        json={"name": "咖啡", "type": "EXPENSE", "color": "#FF8BA7"},
    )
    assert created.status_code == 201
    body = created.json()
    assert body["source"] == "USER"
    assert body["isActive"] is True
    assert body["ruleCount"] == 0
    category_id = int(body["id"])

    duplicate = api_client.post(
        f"{BASE}/categories", json={"name": "咖啡", "type": "EXPENSE"}
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "DUPLICATE_RESOURCE"

    patched = api_client.patch(
        f"{BASE}/categories/{category_id}",
        json={"name": "咖啡因", "color": None, "isActive": False},
    )
    assert patched.status_code == 200
    assert patched.json()["name"] == "咖啡因"
    assert patched.json()["color"] is None
    assert patched.json()["isActive"] is False

    deleted = api_client.delete(f"{BASE}/categories/{category_id}")
    assert deleted.status_code == 204
    names = [item["name"] for item in api_client.get(f"{BASE}/categories").json()]
    assert "咖啡因" not in names


def test_category_delete_conflicts_when_referenced(api_client):
    category = api_client.post(
        f"{BASE}/categories", json={"name": "宠物", "type": "EXPENSE"}
    ).json()
    create_txn(api_client, int(category["id"]))

    response = api_client.delete(f"{BASE}/categories/{category['id']}")
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT"


def test_category_type_filter(api_client):
    expenses = api_client.get(f"{BASE}/categories", params={"type": "EXPENSE"}).json()
    incomes = api_client.get(f"{BASE}/categories", params={"type": "INCOME"}).json()
    assert expenses and incomes
    assert {item["type"] for item in expenses} == {"EXPENSE"}
    assert {item["type"] for item in incomes} == {"INCOME"}


# ------------------------------------------------------------- 分类建议


def test_category_suggest(api_client):
    hit = api_client.get(f"{BASE}/categories/suggest", params={"name": "星巴克国贸店"}).json()
    assert hit["categoryId"] is not None
    assert hit["matchedBy"] == "BUILTIN"
    assert hit["ruleKeyword"] == "星巴克"

    miss = api_client.get(f"{BASE}/categories/suggest", params={"name": "完全未知商户"}).json()
    assert miss == {
        "categoryId": None,
        "matchedBy": None,
        "keyword": None,
        "ruleKeyword": None,
    }


# ------------------------------------------------------------- 规则 CRUD


def test_rule_crud_and_dry_run(api_client):
    category = api_client.post(
        f"{BASE}/categories", json={"name": "咖啡", "type": "EXPENSE"}
    ).json()

    created = api_client.post(
        f"{BASE}/category-rules",
        json={"keyword": "咖啡因店", "categoryId": int(category["id"])},
    )
    assert created.status_code == 201
    rule = created.json()
    assert rule["isBuiltin"] is False

    duplicate = api_client.post(
        f"{BASE}/category-rules",
        json={"keyword": "咖啡因店", "categoryId": int(category["id"])},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "DUPLICATE_RESOURCE"

    dry = api_client.post(f"{BASE}/category-rules/test", json={"name": "咖啡因店消费"}).json()
    assert dry["matched"] is True
    assert dry["ruleSource"] == "RULE"
    assert dry["ruleKeyword"] == "咖啡因店"
    assert dry["categoryId"] == category["id"]

    missing = api_client.post(f"{BASE}/category-rules/test", json={"name": "毫无关系"}).json()
    assert missing["matched"] is False

    assert api_client.delete(f"{BASE}/category-rules/{rule['id']}").status_code == 204


def test_builtin_rule_is_read_only(api_client):
    rules = api_client.get(f"{BASE}/category-rules").json()
    builtin = next(item for item in rules if item["isBuiltin"])
    response = api_client.delete(f"{BASE}/category-rules/{builtin['id']}")
    assert response.status_code == 409


# --------------------------------------------------------------- 设置


def test_settings_defaults_and_update(api_client):
    initial = api_client.get(f"{BASE}/settings").json()
    assert initial == {
        "hourlyRate": None,
        "persona": "RATIONAL",
        "modules": {"wardrobe": True, "intents": True, "feedback": True},
        "billingCycleStartDay": 1,
    }

    patched = api_client.patch(
        f"{BASE}/settings",
        json={"hourlyRate": 5000, "persona": "GENTLE", "modules": {"wardrobe": False}},
    )
    assert patched.status_code == 200
    body = patched.json()
    assert body["hourlyRate"] == 5000
    assert body["persona"] == "GENTLE"
    assert body["modules"] == {"wardrobe": False, "intents": True, "feedback": True}

    cleared = api_client.patch(f"{BASE}/settings", json={"hourlyRate": None}).json()
    assert cleared["hourlyRate"] is None
    assert cleared["persona"] == "GENTLE"


def test_settings_reject_invalid_persona(api_client):
    response = api_client.patch(f"{BASE}/settings", json={"persona": "UNKNOWN"})
    assert response.status_code == 422


# ------------------------------------------------------ BE-02 分类停用保护


def test_builtin_category_cannot_be_deleted_and_supports_toggle(api_client):
    categories = api_client.get(f"{BASE}/categories").json()
    builtin = next(item for item in categories if item["source"] == "BUILTIN" and item["name"] == "餐饮")
    category_id = int(builtin["id"])

    deleted = api_client.delete(f"{BASE}/categories/{category_id}")
    assert deleted.status_code == 409

    disabled = api_client.patch(f"{BASE}/categories/{category_id}", json={"isActive": False})
    assert disabled.status_code == 200
    assert disabled.json()["isActive"] is False

    inactive = api_client.get(f"{BASE}/categories", params={"isActive": "false"}).json()
    active = api_client.get(f"{BASE}/categories", params={"isActive": "true"}).json()
    assert str(category_id) in {item["id"] for item in inactive}
    assert str(category_id) not in {item["id"] for item in active}
    # 管理页默认仍能看到停用分类，便于重新启用
    all_ids = {item["id"] for item in api_client.get(f"{BASE}/categories").json()}
    assert str(category_id) in all_ids

    enabled = api_client.patch(f"{BASE}/categories/{category_id}", json={"isActive": True})
    assert enabled.status_code == 200
    assert enabled.json()["isActive"] is True


def test_disabled_category_hidden_from_new_classification_but_history_kept(api_client):
    categories = api_client.get(f"{BASE}/categories").json()
    dining = next(item for item in categories if item["name"] == "餐饮")
    dining_id = int(dining["id"])

    # 停用前已归类的历史交易
    history = create_txn(api_client, dining_id)

    api_client.patch(f"{BASE}/categories/{dining_id}", json={"isActive": False})

    # 历史交易仍挂原分类，分类列表仍能提供名称
    detail = api_client.get(f"{BASE}/transactions/{history['id']}").json()
    assert detail["categoryId"] == str(dining_id)
    listed = api_client.get(f"{BASE}/categories").json()
    assert any(item["id"] == str(dining_id) and item["name"] == "餐饮" for item in listed)

    # 编辑历史交易时前端会原样回传当前分类（FE-02）：保留已停用分类应能保存其他字段
    kept = api_client.patch(
        f"{BASE}/transactions/{history['id']}",
        json={"merchant": "星巴克", "categoryId": dining_id},
    )
    assert kept.status_code == 200
    assert kept.json()["categoryId"] == str(dining_id)

    # 新建时显式指定停用分类被拒绝；自动归类也不再命中停用分类
    rejected = api_client.post(
        f"{BASE}/transactions",
        json={
            "merchant": "未知商户",
            "amount": 1200,
            "direction": "EXPENSE",
            "occurredAt": "2026-11-21T12:00:00+08:00",
            "categoryId": dining_id,
        },
    )
    assert rejected.status_code == 422
    auto = create_txn(api_client)
    assert auto["categoryId"] is None
    suggest = api_client.get(f"{BASE}/categories/suggest", params={"name": "星巴克"}).json()
    assert suggest["categoryId"] is None

    # 批量归类同样拒绝停用分类
    batch = api_client.post(
        f"{BASE}/transactions/batch-classify",
        json={"ids": [int(auto["id"])], "categoryId": dining_id},
    )
    assert batch.status_code == 422

    # 把未分类记录改成停用分类同样被拒绝
    reassigned = api_client.patch(
        f"{BASE}/transactions/{auto['id']}", json={"categoryId": dining_id}
    )
    assert reassigned.status_code == 422

    # 重新启用后可恢复归类
    api_client.patch(f"{BASE}/categories/{dining_id}", json={"isActive": True})
    suggest_again = api_client.get(
        f"{BASE}/categories/suggest", params={"name": "星巴克"}
    ).json()
    assert suggest_again["categoryId"] == str(dining_id)


# ---------------------------------------------------- BE-06 自定义账期


def test_settings_billing_cycle_start_day_default_and_validation(api_client):
    assert api_client.get(f"{BASE}/settings").json()["billingCycleStartDay"] == 1

    for valid in (1, 15, 28):
        response = api_client.patch(f"{BASE}/settings", json={"billingCycleStartDay": valid})
        assert response.status_code == 200
        assert response.json()["billingCycleStartDay"] == valid

    for invalid in (0, 29, "5", 5.0, True):
        response = api_client.patch(f"{BASE}/settings", json={"billingCycleStartDay": invalid})
        assert response.status_code == 422


def test_changing_billing_cycle_start_day_returns_history_notice(api_client):
    changed = api_client.patch(f"{BASE}/settings", json={"billingCycleStartDay": 15})
    assert changed.status_code == 200
    body = changed.json()
    assert body["billingCycleStartDay"] == 15
    assert body["billingCycleNotice"]
    assert "历史" in body["billingCycleNotice"]

    same = api_client.patch(f"{BASE}/settings", json={"billingCycleStartDay": 15})
    assert same.status_code == 200
    assert same.json()["billingCycleNotice"] is None

    other = api_client.patch(f"{BASE}/settings", json={"persona": "GENTLE"})
    assert other.status_code == 200
    assert other.json()["billingCycleNotice"] is None


def test_billing_cycle_start_day_affects_stats_budget_trend_and_ledger(api_client):
    api_client.patch(f"{BASE}/settings", json={"billingCycleStartDay": 15})
    before = create_txn(api_client)  # 2026-11-21 -> 2026-11 账期
    assert before["occurredAt"].startswith("2026-11-21")

    # 2026-11-10 在起始日 15 的规则下归属 2026-10 账期
    early = api_client.post(
        f"{BASE}/transactions",
        json={
            "merchant": "未知商户",
            "amount": 3000,
            "direction": "EXPENSE",
            "occurredAt": "2026-11-10T12:00:00+08:00",
        },
    )
    assert early.status_code == 201
    assert early.json()["occurredAt"].startswith("2026-11-10")

    # 账本 month 过滤按账期边界
    november = api_client.get(f"{BASE}/transactions", params={"month": "2026-11"}).json()
    october = api_client.get(f"{BASE}/transactions", params={"month": "2026-10"}).json()
    assert {item["amount"] for item in november["items"]} == {1200}
    assert {item["amount"] for item in october["items"]} == {3000}

    # 统计按账期边界
    nov_summary = api_client.get(f"{BASE}/stats/summary", params={"month": "2026-11"}).json()
    oct_summary = api_client.get(f"{BASE}/stats/summary", params={"month": "2026-10"}).json()
    assert nov_summary["totalExpense"] == 1200
    assert oct_summary["totalExpense"] == 3000

    # 趋势按账期边界
    trend = api_client.get(
        f"{BASE}/stats/monthly", params={"months": 2, "month": "2026-11"}
    ).json()
    assert [(point["month"], point["expense"]) for point in trend] == [
        ("2026-10", 3000),
        ("2026-11", 1200),
    ]

    # 预算预警按账期边界触发（若把 11-10 误算进 11 月，会超过 1300 触发 ALERT）
    api_client.put(f"{BASE}/budget", json={"month": "2026-11", "amount": 1300})
    alerts = api_client.get(f"{BASE}/alerts", params={"period": "2026-11"}).json()
    assert alerts["total"] == 1
    assert alerts["items"][0]["level"] == "WARN"
    assert alerts["items"][0]["actual"] == 1200
