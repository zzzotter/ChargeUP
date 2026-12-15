from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.domain.entities import Transaction
from app.domain.enums import Direction, Source
from app.domain.services.refunds import detect_refund_pairs, linked_transaction_ids

BASE = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)


def make(
    txn_id: int,
    cents: int,
    direction: Direction,
    days: float = 0,
    merchant: str = "星巴克",
    external_id: str | None = None,
) -> Transaction:
    return Transaction(
        id=txn_id,
        source=Source.MANUAL,
        external_id=external_id or f"T{txn_id}",
        amount_cents=cents,
        direction=direction,
        occurred_at=BASE + timedelta(days=days),
        merchant=merchant,
    )


def test_pairs_within_seven_days():
    expense = make(1, 3250, Direction.EXPENSE, days=0)
    refund = make(2, 3250, Direction.INCOME, days=3)
    pairs = detect_refund_pairs([expense, refund])
    assert [(p.original_id, p.refund_id) for p in pairs] == [(1, 2)]
    assert linked_transaction_ids(pairs) == {1, 2}


def test_pairs_beyond_window_as_fallback_without_hard_limit():
    """时间窗口不再是硬性门槛：超过 7 天的同商户同金额退款仍可配对。"""
    expense = make(1, 3250, Direction.EXPENSE, days=0)
    refund = make(2, 3250, Direction.INCOME, days=8)
    pairs = detect_refund_pairs([expense, refund])
    assert [(p.original_id, p.refund_id) for p in pairs] == [(1, 2)]


def test_derived_order_id_pairs_long_delayed_partial_refund():
    """退款单号由原订单号派生时，跨月且商户不同、部分退款也能确定性配对。"""
    expense = make(1, 10000, Direction.EXPENSE, days=0, merchant="淘宝", external_id="ORD-1001")
    refund = make(
        2, 4000, Direction.INCOME, days=45, merchant="退款到账", external_id="ORD-1001-1"
    )
    pairs = detect_refund_pairs([expense, refund])
    assert [(p.original_id, p.refund_id) for p in pairs] == [(1, 2)]


def test_derived_order_id_prefers_longest_original_prefix():
    """前缀嵌套时优先匹配更长的原订单号。"""
    short = make(1, 10000, Direction.EXPENSE, days=0, external_id="ORD-1")
    long = make(2, 10000, Direction.EXPENSE, days=0, external_id="ORD-10")
    refund = make(3, 10000, Direction.INCOME, days=30, external_id="ORD-10_1")
    pairs = detect_refund_pairs([short, long, refund])
    assert [(p.original_id, p.refund_id) for p in pairs] == [(2, 3)]


def test_refund_before_expense_is_not_paired():
    refund = make(2, 3250, Direction.INCOME, days=0)
    expense = make(1, 3250, Direction.EXPENSE, days=1)
    assert detect_refund_pairs([refund, expense]) == []


def test_prefers_same_merchant():
    same_amount_a = make(1, 3250, Direction.EXPENSE, days=0, merchant="星巴克")
    same_amount_b = make(2, 3250, Direction.EXPENSE, days=1, merchant="瑞幸")
    refund = make(3, 3250, Direction.INCOME, days=2, merchant="瑞幸咖啡")
    pairs = detect_refund_pairs([same_amount_a, same_amount_b, refund])
    assert [(p.original_id, p.refund_id) for p in pairs] == [(2, 3)]


def test_one_expense_only_matched_once():
    expense = make(1, 3250, Direction.EXPENSE, days=0)
    refund_a = make(2, 3250, Direction.INCOME, days=1)
    refund_b = make(3, 3250, Direction.INCOME, days=2)
    pairs = detect_refund_pairs([expense, refund_a, refund_b])
    assert len(pairs) == 1


def test_existing_explicit_link_is_respected():
    expense = make(1, 5000, Direction.EXPENSE, days=0)
    refund = make(2, 5000, Direction.INCOME, days=2)
    refund.refund_of_transaction_id = 1
    pairs = detect_refund_pairs([expense, refund])
    assert [(p.original_id, p.refund_id) for p in pairs] == [(1, 2)]


def test_unrelated_merchant_refund_hint_does_not_pair():
    """D-03：商户不可对应时，仅凭「退款」字样不得吞掉无关支出。"""
    expense = make(1, 1000, Direction.EXPENSE, days=0, merchant="咖啡")
    income = make(2, 1000, Direction.INCOME, days=1, merchant="工资-退款")
    assert detect_refund_pairs([expense, income]) == []


def test_partial_refunds_can_pair_multiple_within_remaining_amount():
    expense = make(1, 10000, Direction.EXPENSE, days=0)
    refund_a = make(2, 4000, Direction.INCOME, days=1)
    refund_b = make(3, 4000, Direction.INCOME, days=2)
    refund_over = make(4, 4000, Direction.INCOME, days=3)
    pairs = detect_refund_pairs([expense, refund_a, refund_b, refund_over])
    assert [(p.original_id, p.refund_id) for p in pairs] == [(1, 2), (1, 3)]


def test_explicit_link_ignores_non_expense_original():
    original = make(1, 5000, Direction.EXPENSE, days=0)
    refund = make(2, 5000, Direction.INCOME, days=1)
    refund.refund_of_transaction_id = 1
    original.direction = Direction.TRANSFER
    assert detect_refund_pairs([original, refund]) == []
