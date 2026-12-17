"""12.17 口径调整与缺陷修复的后端验收用例。

覆盖 BE-1 实际花费（全额/部分/多笔/跨账期退款、封顶、工资不影响、转账不计）、
BE-2 预算与预警切换实际花费口径、BE-3 规则启停及停用过滤、BE-5 回归同步。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from app.domain.entities import CategoryRule, Transaction
from app.domain.enums import Direction, Source
from app.domain.services.refunds import RefundPair, aggregate_refund_totals
from app.domain.services.statistics import build_monthly_report
from app.infrastructure.seeding import seed_defaults
from tests.support import ALIPAY_CSV

BASE = "/api/v1"
TZ = ZoneInfo("Asia/Shanghai")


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


def set_budget(client, month: str, amount: int):
    response = client.put(f"{BASE}/budget", json={"month": month, "amount": amount})
    assert response.status_code == 200, response.text
    return response.json()


def month_summary(client, month: str) -> dict:
    response = client.get(f"{BASE}/stats/summary", params={"month": month})
    assert response.status_code == 200, response.text
    return response.json()


def budget_events(client, period: str):
    return client.app.state.container.budgets.events(period)


def active_levels(client, period: str) -> set[str]:
    return {event.level.value for event in budget_events(client, period) if event.is_active}


# --------------------------------------------------------------- 领域层 BE-1


def make_domain_txn(
    txn_id: int,
    cents: int,
    direction: Direction,
    days: float = 0,
    merchant: str = "淘宝",
) -> Transaction:
    return Transaction(
        id=txn_id,
        source=Source.MANUAL,
        external_id=f"T{txn_id}",
        amount_cents=cents,
        direction=direction,
        occurred_at=datetime(2026, 11, 1, 4, 0, tzinfo=UTC) + timedelta(days=days),
        merchant=merchant,
    )


def test_aggregate_refund_totals_caps_at_original_and_ignores_transfer():
    expense = make_domain_txn(1, 10000, Direction.EXPENSE)
    refund_a = make_domain_txn(2, 6000, Direction.INCOME, days=1)
    refund_b = make_domain_txn(3, 6000, Direction.INCOME, days=2)
    transfer = make_domain_txn(4, 5000, Direction.TRANSFER)
    transfer_refund = make_domain_txn(5, 5000, Direction.INCOME, days=1)
    totals = aggregate_refund_totals(
        [expense, refund_a, refund_b, transfer, transfer_refund],
        [
            RefundPair(1, 2),
            RefundPair(1, 3),
            RefundPair(4, 5),
        ],
    )
    assert totals == {1: 10000}


def test_monthly_report_actual_expense_default_param_derives_from_pairs():
    expense = make_domain_txn(1, 10000, Direction.EXPENSE)
    refund = make_domain_txn(2, 4000, Direction.INCOME, days=2)
    report = build_monthly_report(
        period="2026-11",
        transactions=[expense, refund],
        refund_pairs=[RefundPair(1, 2)],
        category_names={},
        tzinfo=TZ,
    )
    assert report.expense_cents == 10000
    assert report.income_cents == 4000
    assert report.actual_expense_cents == 6000


def test_monthly_report_actual_expense_uses_external_global_refund_totals():
    # 原单在 11 月、退款在别的账期：映射由应用层从全量交易构建后传入
    expense = make_domain_txn(1, 10000, Direction.EXPENSE)
    report = build_monthly_report(
        period="2026-11",
        transactions=[expense],
        refund_pairs=[RefundPair(1, 99)],
        category_names={},
        tzinfo=TZ,
        refund_totals_by_original={1: 4000},
    )
    assert report.expense_cents == 10000
    assert report.actual_expense_cents == 6000


def test_monthly_report_actual_expense_caps_refund_at_expense_amount():
    expense = make_domain_txn(1, 10000, Direction.EXPENSE)
    report = build_monthly_report(
        period="2026-11",
        transactions=[expense],
        refund_pairs=[],
        category_names={},
        tzinfo=TZ,
        refund_totals_by_original={1: 15000},
    )
    assert report.actual_expense_cents == 0


# --------------------------------------------------------------- API BE-1 / BE-2


def test_summary_actual_expense_full_refund_zero_and_budget_not_triggered(api_client):
    set_budget(api_client, "2026-11", 100000)
    create_txn(api_client, "淘宝", 90000)
    assert active_levels(api_client, "2026-11") == {"WARN"}

    create_txn(
        api_client,
        "淘宝",
        90000,
        direction="INCOME",
        occurred_at="2026-11-12T12:00:00+08:00",
    )
    summary = month_summary(api_client, "2026-11")
    assert summary["totalExpense"] == 90000
    assert summary["totalIncome"] == 90000
    assert summary["actualExpense"] == 0
    assert summary["netBalance"] == 0

    # 全额退款后回落撤销，历史事件行保留
    assert active_levels(api_client, "2026-11") == set()
    assert len(budget_events(api_client, "2026-11")) == 1
    # 再次保存预算不会按总支出重新触发
    set_budget(api_client, "2026-11", 100000)
    assert active_levels(api_client, "2026-11") == set()


def test_summary_actual_expense_partial_refund_and_gross_reports_kept(api_client):
    set_budget(api_client, "2026-11", 100000)
    create_txn(api_client, "淘宝", 90000)
    assert active_levels(api_client, "2026-11") == {"WARN"}

    create_txn(
        api_client,
        "淘宝",
        40000,
        direction="INCOME",
        occurred_at="2026-11-12T12:00:00+08:00",
    )
    summary = month_summary(api_client, "2026-11")
    assert summary["totalExpense"] == 90000
    assert summary["totalIncome"] == 40000
    assert summary["actualExpense"] == 50000
    assert summary["netBalance"] == 50000
    assert active_levels(api_client, "2026-11") == set()

    # 分类分布与趋势图继续使用总额法
    categories = api_client.get(f"{BASE}/stats/categories", params={"month": "2026-11"}).json()
    assert sum(item["amount"] for item in categories) == 90000
    trend = api_client.get(
        f"{BASE}/stats/monthly", params={"months": 1, "month": "2026-11"}
    ).json()
    assert trend[0]["expense"] == 90000

    # 继续消费后实际花费重新越线，同一事件行重新激活
    create_txn(
        api_client,
        "淘宝",
        30000,
        occurred_at="2026-11-15T12:00:00+08:00",
    )
    summary = month_summary(api_client, "2026-11")
    assert summary["actualExpense"] == 80000
    assert active_levels(api_client, "2026-11") == {"WARN"}
    assert len(budget_events(api_client, "2026-11")) == 1


def test_multiple_partial_refunds_sum_against_single_original(api_client):
    create_txn(api_client, "淘宝", 10000, occurred_at="2026-11-01T12:00:00+08:00")
    create_txn(
        api_client, "淘宝", 4000, direction="INCOME", occurred_at="2026-11-02T12:00:00+08:00"
    )
    create_txn(
        api_client, "淘宝", 4000, direction="INCOME", occurred_at="2026-11-03T12:00:00+08:00"
    )
    summary = month_summary(api_client, "2026-11")
    assert summary["totalExpense"] == 10000
    assert summary["totalIncome"] == 8000
    assert summary["actualExpense"] == 2000
    assert summary["refundIncomeCount"] == 2


def test_cross_period_refund_reduces_original_period_actual_expense(api_client):
    set_budget(api_client, "2026-01", 100000)
    create_txn(api_client, "淘宝", 90000, occurred_at="2026-01-10T12:00:00+08:00")
    assert active_levels(api_client, "2026-01") == {"WARN"}

    # 3 月的退款仍冲减 1 月原单，不计入 3 月实际花费
    refund = create_txn(
        api_client, "淘宝", 40000, direction="INCOME", occurred_at="2026-03-05T12:00:00+08:00"
    )
    january = month_summary(api_client, "2026-01")
    march = month_summary(api_client, "2026-03")
    assert january["totalExpense"] == 90000
    assert january["totalIncome"] == 0
    assert january["actualExpense"] == 50000
    assert january["netBalance"] == 90000
    assert march["totalExpense"] == 0
    assert march["totalIncome"] == 40000
    assert march["actualExpense"] == 0
    assert march["netBalance"] == -40000

    # 跨账期退款同步触发原单账期的预警复核与回落撤销
    assert active_levels(api_client, "2026-01") == set()
    assert len(budget_events(api_client, "2026-01")) == 1

    # 软删除退款后原单账期实际花费恢复，预警重新激活
    deleted = api_client.delete(f"{BASE}/transactions/{refund['id']}")
    assert deleted.status_code == 204
    january = month_summary(api_client, "2026-01")
    assert january["actualExpense"] == 90000
    assert active_levels(api_client, "2026-01") == {"WARN"}
    assert len(budget_events(api_client, "2026-01")) == 1


def test_salary_income_does_not_affect_actual_expense_or_alerts(api_client):
    set_budget(api_client, "2026-11", 100000)
    create_txn(api_client, "星巴克", 80000, occurred_at="2026-11-05T12:00:00+08:00")
    assert active_levels(api_client, "2026-11") == {"WARN"}

    create_txn(
        api_client,
        "工资",
        500000,
        direction="INCOME",
        occurred_at="2026-11-06T12:00:00+08:00",
    )
    summary = month_summary(api_client, "2026-11")
    assert summary["totalExpense"] == 80000
    assert summary["totalIncome"] == 500000
    # 工资不影响实际花费，即使净流出为负预警仍按实际花费保持生效
    assert summary["actualExpense"] == 80000
    assert summary["netBalance"] == -420000
    assert active_levels(api_client, "2026-11") == {"WARN"}


def test_transfer_and_cross_period_refund_via_import(api_client):
    response = api_client.post(
        f"{BASE}/imports/csv",
        files={"file": ("alipay.csv", ALIPAY_CSV.read_bytes(), "text/csv")},
    )
    assert response.status_code == 201
    summary = month_summary(api_client, "2026-11")
    # 总支出含已退款原单 257.10；实际花费扣除配对退款 32.50；转账 100.00 不计
    assert summary["totalExpense"] == 25710
    assert summary["totalIncome"] == 3250
    assert summary["actualExpense"] == 22460
    assert summary["netBalance"] == 22460
    assert summary["excludedTransferCount"] == 1


# --------------------------------------------------------------- BE-3 规则启停


def test_builtin_rule_can_be_disabled_and_reenabled(api_client):
    categories = api_client.get(f"{BASE}/categories").json()
    dining_id = next(item["id"] for item in categories if item["name"] == "餐饮")
    rules = api_client.get(f"{BASE}/category-rules").json()
    builtin = next(rule for rule in rules if rule["keyword"] == "星巴克" and rule["isBuiltin"])
    assert builtin["isActive"] is True

    # 停用前，历史交易自动归类
    history = create_txn(api_client, "星巴克国贸店", 3250)
    assert history["categoryId"] == dining_id
    hit = api_client.get(f"{BASE}/categories/suggest", params={"name": "星巴克国贸店"}).json()
    assert hit["categoryId"] == dining_id

    disabled = api_client.patch(
        f"{BASE}/category-rules/{builtin['id']}", json={"isActive": False}
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["isActive"] is False
    listed = api_client.get(f"{BASE}/category-rules").json()
    assert next(rule for rule in listed if rule["id"] == builtin["id"])["isActive"] is False

    # 停用后不再参与建议、干跑与自动归类
    miss = api_client.get(f"{BASE}/categories/suggest", params={"name": "星巴克国贸店"}).json()
    assert miss["categoryId"] is None
    dry = api_client.post(f"{BASE}/category-rules/test", json={"name": "星巴克国贸店"}).json()
    assert dry["matched"] is False
    auto = create_txn(api_client, "星巴克国贸店", 3250)
    assert auto["categoryId"] is None

    # 历史账目保持原分类
    detail = api_client.get(f"{BASE}/transactions/{history['id']}").json()
    assert detail["categoryId"] == dining_id

    # 内置规则删除保护继续有效
    deleted = api_client.delete(f"{BASE}/category-rules/{builtin['id']}")
    assert deleted.status_code == 409

    # 幂等播种不会重新插入或恢复停用状态（重启后状态保留）
    before_count = len(listed)
    container = api_client.app.state.container
    seed_defaults(container.database.unit_of_work)
    after = api_client.get(f"{BASE}/category-rules").json()
    assert len(after) == before_count
    assert next(rule for rule in after if rule["id"] == builtin["id"])["isActive"] is False

    # 重新启用后恢复自动归类
    enabled = api_client.patch(
        f"{BASE}/category-rules/{builtin['id']}", json={"isActive": True}
    )
    assert enabled.status_code == 200
    assert enabled.json()["isActive"] is True
    suggest_again = api_client.get(
        f"{BASE}/categories/suggest", params={"name": "星巴克国贸店"}
    ).json()
    assert suggest_again["categoryId"] == dining_id
    recategorized = create_txn(api_client, "星巴克国贸店", 3250)
    assert recategorized["categoryId"] == dining_id


def test_user_rule_can_be_toggled_and_missing_rule_is_404(api_client):
    category = api_client.post(
        f"{BASE}/categories", json={"name": "咖啡", "type": "EXPENSE"}
    ).json()
    created = api_client.post(
        f"{BASE}/category-rules",
        json={"keyword": "咖啡因店", "categoryId": int(category["id"])},
    )
    assert created.status_code == 201
    rule = created.json()
    assert rule["isActive"] is True

    disabled = api_client.patch(f"{BASE}/category-rules/{rule['id']}", json={"isActive": False})
    assert disabled.status_code == 200
    assert disabled.json()["isActive"] is False
    dry = api_client.post(f"{BASE}/category-rules/test", json={"name": "咖啡因店消费"}).json()
    assert dry["matched"] is False

    enabled = api_client.patch(f"{BASE}/category-rules/{rule['id']}", json={"isActive": True})
    assert enabled.status_code == 200
    dry_again = api_client.post(f"{BASE}/category-rules/test", json={"name": "咖啡因店消费"}).json()
    assert dry_again["matched"] is True

    missing = api_client.patch(f"{BASE}/category-rules/999999", json={"isActive": False})
    assert missing.status_code == 404
    invalid = api_client.patch(f"{BASE}/category-rules/{rule['id']}", json={})
    assert invalid.status_code == 422


# --------------------------------------------------------------- 迁移 / 模型


def test_category_rule_entity_defaults_active():
    rule = CategoryRule(keyword="测试", category_id=1)
    assert rule.is_active is True
