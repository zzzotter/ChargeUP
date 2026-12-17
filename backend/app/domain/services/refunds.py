"""退款关联识别（SRS F-P0-03）。

只认定「看起来确实是退款」的配对，避免把普通收入（如工资）当成退款剔除：
1. 显式 `refund_of_transaction_id` 关联 —— 总是采信；
2. 订单号派生关系（退款单号由原订单号加后缀派生）—— 确定性配对，不受时间窗口限制；
3. 自动匹配兜底：金额不超过原支出剩余可退金额、方向相反、退款不早于原支出，
   且商户可对应。时间窗口只作为优先级参考，不再作为硬性门槛。
商户无法对应且无退款语义的收入不参与配对，继续按普通收入计入统计。
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import timedelta

from app.domain.entities import Transaction
from app.domain.enums import Direction
from app.domain.services.categorization import normalize_text

DEFAULT_REFUND_WINDOW = timedelta(days=7)


def is_derived_refund_order_id(refund_external_id: str, original_external_id: str) -> bool:
    """判断退款单号是否由原订单号派生（原单号后追加非空后缀）。"""
    refund_id = (refund_external_id or "").strip()
    original_id = (original_external_id or "").strip()
    if not refund_id or not original_id or refund_id == original_id:
        return False
    if not refund_id.startswith(original_id):
        return False
    return bool(refund_id[len(original_id) :])


@dataclass(frozen=True)
class RefundPair:
    original_id: int
    refund_id: int


def _merchant_matches(left: Transaction, right: Transaction) -> bool:
    left_name = normalize_text(left.merchant)
    right_name = normalize_text(right.merchant)
    if not left_name or not right_name:
        return False
    return left_name in right_name or right_name in left_name


def _is_auto_pairable(expense: Transaction, income: Transaction) -> bool:
    """自动配对必须同时满足金额相反 + 时间窗口内 + 商户可对应。

    D-03：仅有「退款」字样但商户完全无关的收入不得吞掉支出，
    这类记录应作为普通收入参与统计，必要时再人工确认。
    """
    return _merchant_matches(expense, income)


def detect_refund_pairs(
    transactions: Sequence[Transaction],
    window: timedelta = DEFAULT_REFUND_WINDOW,
) -> list[RefundPair]:
    """在给定交易集合内识别退款对，返回按退款时间排序的结果。

    支持全额与部分退款：退款金额不超过原支出剩余可退金额。优先按订单号派生关系
    做确定性配对（不受时间窗口限制），其余再按金额/商户启发式匹配；时间窗口仅用于
    优先级排序，不再硬性拒绝超窗口的真实退款。
    """
    known = {txn.id: txn for txn in transactions if txn.id is not None}
    used_refunds: set[int] = set()
    pairs: list[RefundPair] = []

    expenses = [t for t in transactions if t.direction is Direction.EXPENSE and t.id is not None]
    remaining: dict[int, int] = {t.id: t.amount_cents for t in expenses if t.id is not None}
    expense_by_id = {t.id: t for t in expenses if t.id is not None}

    # 1. 尊重已存在的显式关联
    for txn in transactions:
        if txn.id is None or txn.refund_of_transaction_id is None:
            continue
        original = known.get(txn.refund_of_transaction_id)
        if original is None or original.id is None:
            continue
        if original.direction is not Direction.EXPENSE:
            continue
        if txn.direction is not Direction.INCOME:
            continue
        if txn.id in used_refunds:
            continue
        used_refunds.add(txn.id)
        if original.id in remaining:
            remaining[original.id] = max(0, remaining[original.id] - txn.amount_cents)
        pairs.append(RefundPair(original_id=original.id, refund_id=txn.id))

    incomes = sorted(
        (t for t in transactions if t.direction is Direction.INCOME and t.id is not None),
        key=lambda t: (t.occurred_at, t.id or 0),
    )

    # 2. 订单号派生关系：确定性配对，不受时间窗口/商户名称差异限制
    for refund in incomes:
        if refund.id is None or refund.id in used_refunds:
            continue
        best: tuple[tuple[int, int], Transaction] | None = None
        for expense in expenses:
            if expense.id is None or expense.id not in expense_by_id:
                continue
            leftover = remaining.get(expense.id, 0)
            if leftover <= 0 or refund.amount_cents > leftover:
                continue
            if not is_derived_refund_order_id(refund.external_id, expense.external_id):
                continue
            # 前缀嵌套时优先匹配更长的原订单号，其次按 id 稳定排序
            key = (-len(expense.external_id), expense.id)
            if best is None or key < best[0]:
                best = (key, expense)
        if best is not None and best[1].id is not None:
            expense = best[1]
            used_refunds.add(refund.id)
            remaining[expense.id] = max(0, remaining[expense.id] - refund.amount_cents)
            pairs.append(RefundPair(original_id=expense.id, refund_id=refund.id))

    # 3. 自动匹配兜底：金额不超过原支出 + 商户可对应；时间窗口仅作优先级参考
    for refund in incomes:
        if refund.id is None or refund.id in used_refunds:
            continue
        best: tuple[tuple[int, int, int, int, int], Transaction] | None = None
        for expense in expenses:
            if expense.id is None or expense.id not in expense_by_id:
                continue
            leftover = remaining.get(expense.id, 0)
            if leftover <= 0 or refund.amount_cents > leftover:
                continue
            delta = refund.occurred_at - expense.occurred_at
            if delta < timedelta(0):
                continue
            if not _is_auto_pairable(expense, refund):
                continue
            # 优先刚好抵完剩余金额、其次窗口内、再按时间与 id 稳定排序
            score = (
                0 if refund.amount_cents == leftover else 1,
                0 if delta <= window else 1,
                int(delta.total_seconds()),
                expense.id,
                refund.id,
            )
            if best is None or score < best[0]:
                best = (score, expense)
        if best is not None and best[1].id is not None:
            expense = best[1]
            used_refunds.add(refund.id)
            remaining[expense.id] = max(0, remaining[expense.id] - refund.amount_cents)
            pairs.append(RefundPair(original_id=expense.id, refund_id=refund.id))

    pairs.sort(key=lambda pair: pair.refund_id)
    return pairs


def linked_transaction_ids(pairs: Iterable[RefundPair]) -> set[int]:
    """退款对涉及的所有交易 id（统计时全部剔除）。"""
    result: set[int] = set()
    for pair in pairs:
        result.add(pair.original_id)
        result.add(pair.refund_id)
    return result


def aggregate_refund_totals(
    transactions: Sequence[Transaction],
    refund_pairs: Sequence[RefundPair],
) -> dict[int, int]:
    """按原单归集全部实际退款（含跨账期退款），累计以原单金额为上限。

    仅统计「支出原单 + 收入退款」配对；转账与普通收入不参与。
    退款对来自全量未删除交易的全局配对，返回值供实际花费派生计算使用。
    """
    by_id = {txn.id: txn for txn in transactions if txn.id is not None}
    totals: dict[int, int] = {}
    seen_refunds: set[int] = set()
    for pair in refund_pairs:
        if pair.refund_id in seen_refunds:
            continue
        original = by_id.get(pair.original_id)
        refund = by_id.get(pair.refund_id)
        if original is None or refund is None:
            continue
        if original.direction is not Direction.EXPENSE:
            continue
        if refund.direction is not Direction.INCOME:
            continue
        seen_refunds.add(pair.refund_id)
        refunded = totals.get(pair.original_id, 0) + refund.amount_cents
        totals[pair.original_id] = min(original.amount_cents, refunded)
    return totals
