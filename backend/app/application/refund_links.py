"""退款关联持久化：写入/编辑/删除时把识别结果同步到 refund_of_transaction_id。

统计与账本共用同一事实来源：交易写入后即持久化配对结果，人工取消则写入
refund_link_suppressed，后续自动配对不再恢复；显式/历史关联继续被信任。

性能（O-R1）：写入路径不再每次 list_all() 全量重算，而是按本次变更交易定位
受影响的原单/退款及其候选项（同商户时间窗、订单号前缀、已有关联），仅加载并
重算局部范围；单笔创建/编辑的成本与账本历史总规模无关。
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.domain.entities import Transaction
from app.domain.enums import Direction
from app.domain.ports.repositories import UnitOfWork
from app.domain.services.refunds import (
    DEFAULT_REFUND_WINDOW,
    _merchant_related,
    _partial_amount_credible,
    auto_match_window,
    detect_refund_pairs,
    is_derived_refund_order_id,
)


@dataclass(frozen=True)
class RefundLinkChange:
    """一次交易写入前后的快照；before 为 None 表示新建，after 为 None 表示未保留。"""

    before: Transaction | None
    after: Transaction | None


def _merge_ranges(
    ranges: Iterable[tuple[datetime, datetime]],
) -> list[tuple[datetime, datetime]]:
    ordered = sorted(ranges, key=lambda item: item[0])
    merged: list[tuple[datetime, datetime]] = []
    for start, end in ordered:
        if merged and start <= merged[-1][1]:
            prev_start, prev_end = merged[-1]
            if end > prev_end:
                merged[-1] = (prev_start, end)
            continue
        merged.append((start, end))
    return merged


def original_moments_for_ids(
    uow: UnitOfWork,
    original_ids: Iterable[int | None],
) -> list[datetime]:
    """按原单 id 返回未删除支出原单的发生时间（账期通知用）。"""
    ids = [int(item) for item in original_ids if item is not None]
    if not ids:
        return []
    originals = uow.transactions.get_many(ids)
    return [
        txn.occurred_at
        for txn in originals
        if txn.direction is Direction.EXPENSE and txn.id is not None
    ]


def linked_original_moments_for_ids(
    uow: UnitOfWork,
    transaction_ids: Iterable[int | None],
) -> list[datetime]:
    """按已持久化的退款关联返回原单发生时间（供账期通知使用）。"""
    ids = [int(item) for item in transaction_ids if item is not None]
    if not ids:
        return []
    transactions = uow.transactions.get_many(ids)
    original_ids = {
        txn.refund_of_transaction_id
        for txn in transactions
        if txn.direction is Direction.INCOME and txn.refund_of_transaction_id is not None
    }
    return original_moments_for_ids(uow, original_ids)


def refund_excess_for_original(
    uow: UnitOfWork,
    original: Transaction,
    window: timedelta = DEFAULT_REFUND_WINDOW,
) -> int:
    """单个原单的超额退款金额（用于交易详情/编辑提示），不做全量配对。

    与 aggregate_refund_excess 口径一致：已关联退款全部累计，再叠加至多一笔
    同商户、时间窗内、金额可信但未配对的疑似退款（超出原单部分才计超额）。
    """
    if (
        original.id is None
        or original.is_deleted
        or original.direction is not Direction.EXPENSE
    ):
        return 0
    raw = sum(
        income.amount_cents
        for income in uow.transactions.list_linked_refunds([original.id])
        if income.direction is Direction.INCOME and not income.refund_link_suppressed
    )
    max_window = auto_match_window(window)
    best_candidate: Transaction | None = None
    for income in uow.transactions.list_in_ranges(
        [(original.occurred_at, original.occurred_at + max_window)],
        direction=Direction.INCOME,
        inclusive=True,
    ):
        if (
            income.id is None
            or income.refund_of_transaction_id is not None
            or income.refund_link_suppressed
        ):
            continue
        if income.occurred_at < original.occurred_at:
            continue
        if not _merchant_related(original, income):
            continue
        if income.amount_cents > original.amount_cents:
            continue
        if not _partial_amount_credible(
            income.amount_cents, original.amount_cents, income
        ):
            continue
        if best_candidate is None or (income.occurred_at, income.id) < (
            best_candidate.occurred_at,
            best_candidate.id or 0,
        ):
            best_candidate = income
    if best_candidate is not None:
        raw += best_candidate.amount_cents
    return max(0, raw - original.amount_cents)


def reconcile_refund_links(
    uow: UnitOfWork,
    now,
    window: timedelta = DEFAULT_REFUND_WINDOW,
    *,
    changes: Sequence[RefundLinkChange] | None = None,
) -> list[int]:
    """同步退款关联并返回发生变更的交易 id。

    传入 changes 时只重算受影响交易及其候选项（增量）；未传入时退化为全量
    重算，仅供修复/测试等显式场景使用。
    """
    if changes is None:
        return _reconcile_full(uow, now, window)
    return _reconcile_changes(uow, now, window, changes)


def _reconcile_full(
    uow: UnitOfWork,
    now,
    window: timedelta,
) -> list[int]:
    scope = uow.transactions.list_all()
    pairs = detect_refund_pairs(scope, window)
    desired = {pair.refund_id: pair.original_id for pair in pairs}
    changed: list[int] = []
    for transaction in scope:
        if transaction.id is None:
            continue
        target = (
            desired.get(transaction.id)
            if transaction.direction is Direction.INCOME
            else None
        )
        if target == transaction.refund_of_transaction_id:
            continue
        if target is None and transaction.refund_of_transaction_id is None:
            continue
        transaction.refund_of_transaction_id = target
        # 自动配对/清理不是用户人工取消，保持 suppressed 标记由人工操作维护
        transaction.updated_at = now
        uow.transactions.update(transaction)
        changed.append(transaction.id)
    return changed


def _reconcile_changes(
    uow: UnitOfWork,
    now,
    window: timedelta,
    changes: Sequence[RefundLinkChange],
) -> list[int]:
    if not changes:
        return []
    max_window = auto_match_window(window)

    active_direct_ids: set[int] = set()
    candidate_income_ids: set[int] = set()
    free_income_ids: set[int] = set()
    invalid_target_ids: set[int] = set()
    delta_expense_ids: set[int] = set()
    after_snapshots: dict[int, Transaction] = {}

    for change in changes:
        before, after = change.before, change.after
        reference = after if after is not None else before
        if reference is None or reference.id is None:
            continue
        transaction_id = reference.id
        before_active = before is not None and before.id is not None and not before.is_deleted
        after_active = after is not None and not after.is_deleted
        before_direction = before.direction if before_active and before is not None else None
        after_direction = after.direction if after_active and after is not None else None

        if (
            before_active
            and before is not None
            and before_direction is Direction.INCOME
            and before.refund_of_transaction_id is not None
        ):
            new_link = (
                after.refund_of_transaction_id
                if after_active
                and after is not None
                and after_direction is Direction.INCOME
                else None
            )
            if before.refund_of_transaction_id != new_link:
                # 收入被删除/改方向/改关联：旧原单释放可退额度
                delta_expense_ids.add(before.refund_of_transaction_id)

        if before_active and before is not None and before_direction is Direction.EXPENSE:
            if not (after_active and after_direction is Direction.EXPENSE):
                invalid_target_ids.add(transaction_id)

        if after_active and after is not None:
            active_direct_ids.add(transaction_id)
            after_snapshots[transaction_id] = after
            if after_direction is Direction.EXPENSE:
                delta_expense_ids.add(transaction_id)
            elif after_direction is Direction.INCOME:
                candidate_income_ids.add(transaction_id)
                free_income_ids.add(transaction_id)

    if not (
        active_direct_ids
        or candidate_income_ids
        or invalid_target_ids
        or delta_expense_ids
    ):
        return []

    scope: dict[int, Transaction] = {}

    def include(transaction: Transaction | None) -> None:
        if transaction is None or transaction.id is None or transaction.is_deleted:
            return
        scope.setdefault(transaction.id, transaction)

    loaded = {
        txn.id: txn
        for txn in uow.transactions.get_many(
            sorted(active_direct_ids | delta_expense_ids)
        )
        if txn.id is not None
    }
    for transaction_id in active_direct_ids:
        include(loaded.get(transaction_id) or after_snapshots.get(transaction_id))

    # 1. 被删除/改方向的原单：指向它的退款失去原单，需要重新判定
    if invalid_target_ids:
        for income in uow.transactions.list_linked_refunds(sorted(invalid_target_ids)):
            if income.direction is not Direction.INCOME or income.id is None:
                continue
            include(income)
            candidate_income_ids.add(income.id)
            free_income_ids.add(income.id)

    # 2. 可退额度新增/变化的原单：找出此前未配对、现在可能配上的收入
    active_delta_expenses = {
        transaction_id: txn
        for transaction_id, txn in loaded.items()
        if transaction_id in delta_expense_ids
        and txn.direction is Direction.EXPENSE
        and not txn.is_deleted
    }
    for expense in active_delta_expenses.values():
        include(expense)
    if active_delta_expenses:
        delta_expenses = list(active_delta_expenses.values())
        ranges = _merge_ranges(
            (expense.occurred_at, expense.occurred_at + max_window)
            for expense in delta_expenses
        )
        for income in uow.transactions.list_in_ranges(
            ranges, direction=Direction.INCOME, inclusive=True
        ):
            if income.id is None or income.refund_of_transaction_id is not None:
                continue
            if income.refund_link_suppressed:
                continue
            if any(_merchant_related(expense, income) for expense in delta_expenses):
                include(income)
                candidate_income_ids.add(income.id)

        derived_prefixes = [
            (expense.external_id or "").strip()
            for expense in delta_expenses
            if (expense.external_id or "").strip()
        ]
        if derived_prefixes:
            for income in uow.transactions.list_with_external_prefixes(
                derived_prefixes, direction=Direction.INCOME
            ):
                if (
                    income.id is None
                    or income.refund_of_transaction_id is not None
                    or income.refund_link_suppressed
                ):
                    continue
                if any(
                    is_derived_refund_order_id(income.external_id, expense.external_id)
                    for expense in delta_expenses
                ):
                    include(income)
                    candidate_income_ids.add(income.id)

    # 3. 载入其余需要重算的候选收入
    missing_income_ids = [
        transaction_id
        for transaction_id in candidate_income_ids
        if transaction_id not in scope
    ]
    if missing_income_ids:
        for income in uow.transactions.get_many(sorted(missing_income_ids)):
            if income.direction is Direction.INCOME:
                include(income)

    # 4. 新变更/失效关联的收入：展开其全部候选支出（同商户时间窗 + 订单号派生）
    free_incomes = [
        scope[transaction_id]
        for transaction_id in sorted(free_income_ids)
        if transaction_id in scope
        and scope[transaction_id].direction is Direction.INCOME
        and not scope[transaction_id].is_deleted
    ]
    if free_incomes:
        ranges = _merge_ranges(
            (income.occurred_at - max_window, income.occurred_at)
            for income in free_incomes
        )
        for expense in uow.transactions.list_in_ranges(
            ranges, direction=Direction.EXPENSE, inclusive=True
        ):
            if expense.id is None:
                continue
            if any(_merchant_related(expense, income) for income in free_incomes):
                include(expense)

        prefixes: set[str] = set()
        for income in free_incomes:
            external_id = (income.external_id or "").strip()
            for length in range(1, len(external_id)):
                prefixes.add(external_id[:length])
        if prefixes:
            for expense in uow.transactions.list_by_external_ids(
                sorted(prefixes), direction=Direction.EXPENSE
            ):
                if expense.id is None:
                    continue
                if any(
                    is_derived_refund_order_id(income.external_id, expense.external_id)
                    for income in free_incomes
                ):
                    include(expense)

    # 5. 关联闭包：显式/已有关联的原单，以及这些原单现有的全部退款
    pinned_target_ids = {
        txn.refund_of_transaction_id
        for txn in scope.values()
        if txn.direction is Direction.INCOME and txn.refund_of_transaction_id is not None
    }
    missing_target_ids = sorted(
        target_id for target_id in pinned_target_ids if target_id not in scope
    )
    if missing_target_ids:
        for target in uow.transactions.get_many(missing_target_ids):
            if target.direction is Direction.EXPENSE:
                include(target)

    expense_ids = sorted(
        txn.id
        for txn in scope.values()
        if txn.direction is Direction.EXPENSE and txn.id is not None
    )
    if expense_ids:
        for income in uow.transactions.list_linked_refunds(expense_ids):
            if income.direction is Direction.INCOME:
                include(income)

    if not scope:
        return []

    # 6. 仅在局部范围上重算配对并持久化差异
    scope_transactions = sorted(
        scope.values(), key=lambda txn: (txn.occurred_at, txn.id or 0)
    )
    pairs = detect_refund_pairs(scope_transactions, window)
    desired = {pair.refund_id: pair.original_id for pair in pairs}
    changed: list[int] = []
    for transaction in scope_transactions:
        if transaction.id is None:
            continue
        target = (
            desired.get(transaction.id)
            if transaction.direction is Direction.INCOME
            else None
        )
        if target == transaction.refund_of_transaction_id:
            continue
        if target is None and transaction.refund_of_transaction_id is None:
            continue
        transaction.refund_of_transaction_id = target
        transaction.updated_at = now
        uow.transactions.update(transaction)
        changed.append(transaction.id)
    return changed


__all__ = [
    "RefundLinkChange",
    "linked_original_moments_for_ids",
    "original_moments_for_ids",
    "reconcile_refund_links",
    "refund_excess_for_original",
]
