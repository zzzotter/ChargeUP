"""退款关联识别（SRS F-P0-03）。

只认定「看起来确实是退款」的配对，避免把普通收入（如工资、返现）当成退款剔除：
1. 显式/人工关联 `refund_of_transaction_id` —— 总是采信（用户可取消，取消后不再自动配对）；
2. 订单号派生关系（退款单号由原订单号加后缀派生）—— 确定性配对，不受时间窗口限制；
3. 自动匹配兜底：方向相反、退款不早于原支出、在硬性时间上限内、商户相等
   （或金额等于剩余可退金额时允许商户包含关系），且满足以下金额可信度之一：
   - 全额退完当前剩余可退金额；
   - 带明确退款语义（商户/备注含「退款/退货/退费/退回」等）；
   - 部分退款金额不低于剩余可退金额的 1/3（避免把 20% 之类的小额返现误判为退款）。

硬性时间上限：自动匹配最多回溯 max(退款窗口, 90 天)，超窗收入一律按普通收入处理；
订单号派生与显式关联不受此上限约束。自动配对结果由应用层持久化到
`refund_of_transaction_id`，账本与统计共用同一事实来源。

性能（O-R1）：按商户名与时间窗建立支出候选索引，按 external_id 前缀索引派生关系，
避免对全部收入×支出做叉乘；统计与超额归集共用同一候选索引。
"""

from __future__ import annotations

import bisect
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import timedelta

from app.domain.entities import Transaction
from app.domain.enums import Direction
from app.domain.services.categorization import normalize_text

DEFAULT_REFUND_WINDOW = timedelta(days=7)
MAX_AUTO_REFUND_WINDOW = timedelta(days=90)

# 部分退款至少覆盖当前剩余可退金额的 1/3（分子/分母），否则需有明确退款语义
_PARTIAL_REFUND_RATIO_NUM = 1
_PARTIAL_REFUND_RATIO_DEN = 3

_REFUND_HINT_TOKENS = (
    "退款",
    "退货",
    "退费",
    "退回",
    "返还",
    "refund",
    "return",
)

_TRIE_END = None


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
    """商户名规范化后必须完全相等，不再仅凭子串包含自动配对。"""
    left_name = normalize_text(left.merchant)
    right_name = normalize_text(right.merchant)
    if not left_name or not right_name:
        return False
    return left_name == right_name


def merchant_names_related(left: str, right: str) -> bool:
    """商户名相等或存在包含关系（包含关系仅作为全额退款时的弱证据）。"""
    left_name = normalize_text(left)
    right_name = normalize_text(right)
    if not left_name or not right_name:
        return False
    return left_name == right_name or left_name in right_name or right_name in left_name


def _merchant_related(left: Transaction, right: Transaction) -> bool:
    return merchant_names_related(left.merchant, right.merchant)


# 品牌简称⊂公司全称宽松匹配：短名至少达到该字符数，避免单字/常见词偶然命中
_BRAND_MIN_LENGTH = 3


def brand_substring_relation(left: str, right: str) -> bool:
    """判断两个商户名是否构成「品牌简称 ⊂ 公司全称」关系。

    用于同一主体但商户名不一致的退款（如原单「唯品会」、退款「广州唯品会
    电子商务有限公司」）。要求较短名是较长名的真子串且长度达到门槛，降低
    普通公司转账因名称偶然包含而被误判为退款的风险。
    """
    short = normalize_text(left)
    long = normalize_text(right)
    if len(short) > len(long):
        short, long = long, short
    if len(short) < _BRAND_MIN_LENGTH or short == long:
        return False
    return short in long


def _brand_substring_credible(left: Transaction, right: Transaction) -> bool:
    return brand_substring_relation(left.merchant, right.merchant)


def _has_refund_hint(income: Transaction) -> bool:
    text = f"{normalize_text(income.merchant)}|{normalize_text(income.note)}"
    return any(token in text for token in _REFUND_HINT_TOKENS)


def auto_match_window(window: timedelta) -> timedelta:
    """自动配对允许回溯的硬性时间上限。"""
    return max(window, MAX_AUTO_REFUND_WINDOW)


def _max_auto_window(window: timedelta) -> timedelta:
    return auto_match_window(window)


def _partial_amount_credible(amount_cents: int, remaining_cents: int, income: Transaction) -> bool:
    if amount_cents == remaining_cents:
        return True
    if _has_refund_hint(income):
        return True
    # 部分退款至少覆盖剩余可退金额的 1/3，避免小额返现/返利被误判为退款
    return (
        amount_cents * _PARTIAL_REFUND_RATIO_DEN
        >= remaining_cents * _PARTIAL_REFUND_RATIO_NUM
    )


def _is_auto_pairable(
    expense: Transaction,
    income: Transaction,
    remaining_cents: int,
    window: timedelta = DEFAULT_REFUND_WINDOW,
) -> bool:
    """自动配对：硬性时间上限 + 商户相等/全额包含 + 金额可信度。"""
    if income.refund_link_suppressed:
        return False
    if not _merchant_related(expense, income):
        return False
    delta = income.occurred_at - expense.occurred_at
    if delta < timedelta(0) or delta > _max_auto_window(window):
        return False
    if income.amount_cents > remaining_cents or remaining_cents <= 0:
        return False
    if not _merchant_matches(expense, income):
        # 弱证据一（原有）：全额退完剩余可退金额且在短窗口内
        full_weak = income.amount_cents == remaining_cents and delta <= window
        # 弱证据二（新增）：品牌简称 ⊂ 公司全称（如唯品会 / 广州唯品会电子商务有限公司）
        brand_weak = _brand_substring_credible(expense, income)
        if not full_weak and not brand_weak:
            return False
    return _partial_amount_credible(income.amount_cents, remaining_cents, income)


# ----------------------------------------------------------------- 候选索引（O-R1）


def _build_trie(keys: Iterable[str]) -> dict:
    root: dict = {}
    for key in keys:
        node = root
        for char in key:
            node = node.setdefault(char, {})
        node[_TRIE_END] = key
    return root


def _keys_contained_in(text: str, trie: dict) -> set[str]:
    """返回所有作为 text 子串出现在 trie 中的 key。"""
    found: set[str] = set()
    if not text or not trie:
        return found
    length = len(text)
    for start in range(length):
        node = trie
        for index in range(start, length):
            node = node.get(text[index])
            if node is None:
                break
            matched = node.get(_TRIE_END)
            if matched is not None:
                found.add(matched)
    return found


def _related_merchant_map(
    expense_keys: set[str], income_keys: set[str]
) -> dict[str, tuple[str, ...]]:
    """预计算每个收入商户可对应的支出商户 key（精确/被包含/包含），避免逐笔全量比较。"""
    if not expense_keys or not income_keys:
        return {}
    expense_trie = _build_trie(expense_keys)
    income_trie = _build_trie(income_keys)
    contained_by_income: dict[str, set[str]] = {}
    for income_key in income_keys:
        contained_by_income[income_key] = _keys_contained_in(income_key, expense_trie)
    super_by_income: dict[str, list[str]] = defaultdict(list)
    for expense_key in expense_keys:
        for income_key in _keys_contained_in(expense_key, income_trie):
            super_by_income[income_key].append(expense_key)
    related: dict[str, tuple[str, ...]] = {}
    for income_key in income_keys:
        keys: set[str] = set(contained_by_income.get(income_key, ()))
        if income_key in expense_keys:
            keys.add(income_key)
        keys.update(super_by_income.get(income_key, ()))
        related[income_key] = tuple(keys)
    return related


class _ExpenseCandidateIndex:
    """按商户分组 + 时间排序的支出候选索引；并保留 external_id 前缀索引。"""

    def __init__(
        self,
        expenses: Sequence[Transaction],
        incomes: Sequence[Transaction],
    ) -> None:
        groups_raw: dict[str, list[Transaction]] = defaultdict(list)
        external_raw: dict[str, list[Transaction]] = defaultdict(list)
        for expense in expenses:
            if expense.id is None:
                continue
            merchant_key = normalize_text(expense.merchant)
            if merchant_key:
                groups_raw[merchant_key].append(expense)
            external_id = (expense.external_id or "").strip()
            if external_id:
                external_raw[external_id].append(expense)

        self._groups: dict[str, tuple[list[Transaction], list]] = {}
        for key, items in groups_raw.items():
            items.sort(key=lambda txn: (txn.occurred_at, txn.id or 0))
            self._groups[key] = (items, [txn.occurred_at for txn in items])
        self._external_groups = {
            key: sorted(items, key=lambda txn: txn.id or 0)
            for key, items in external_raw.items()
        }
        income_keys = {
            normalize_text(income.merchant)
            for income in incomes
            if normalize_text(income.merchant)
        }
        self._related = _related_merchant_map(set(self._groups.keys()), income_keys)

    def auto_candidates(self, income: Transaction, window: timedelta) -> list[Transaction]:
        merchant_key = normalize_text(income.merchant)
        keys = self._related.get(merchant_key)
        if not keys:
            return []
        max_span = _max_auto_window(window)
        low = income.occurred_at - max_span
        high = income.occurred_at
        candidates: list[Transaction] = []
        for key in keys:
            group = self._groups.get(key)
            if group is None:
                continue
            items, times = group
            left = bisect.bisect_left(times, low)
            right = bisect.bisect_right(times, high)
            if left < right:
                candidates.extend(items[left:right])
        return candidates

    def derived_candidate(
        self, refund: Transaction, remaining: dict[int, int]
    ) -> Transaction | None:
        refund_id = (refund.external_id or "").strip()
        if len(refund_id) <= 1:
            return None
        best: tuple[tuple[int, int], Transaction] | None = None
        for length in range(len(refund_id) - 1, 0, -1):
            group = self._external_groups.get(refund_id[:length])
            if not group:
                continue
            for expense in group:
                if expense.id is None:
                    continue
                leftover = remaining.get(expense.id, 0)
                if leftover <= 0 or refund.amount_cents > leftover:
                    continue
                key = (-length, expense.id)
                if best is None or key < best[0]:
                    best = (key, expense)
            if best is not None:
                break  # 长度从长到短遍历，已找到最长匹配原单前缀
        return best[1] if best is not None else None


def detect_refund_pairs(
    transactions: Sequence[Transaction],
    window: timedelta = DEFAULT_REFUND_WINDOW,
) -> list[RefundPair]:
    """在给定交易集合内识别退款对，返回按退款 id 排序的结果。

    支持全额与部分退款：退款金额不超过原支出剩余可退金额。优先按订单号派生关系
    做确定性配对（不受时间窗口限制），其余再按金额/商户/时间启发式匹配。
    候选范围通过商户/时间窗索引与订单号前缀索引收敛，避免全量叉乘。
    """
    known = {txn.id: txn for txn in transactions if txn.id is not None}
    used_refunds: set[int] = set()
    pairs: list[RefundPair] = []

    expenses = [t for t in transactions if t.direction is Direction.EXPENSE and t.id is not None]
    remaining: dict[int, int] = {t.id: t.amount_cents for t in expenses if t.id is not None}

    # 1. 尊重已存在的显式/人工关联（已人工取消的退款不再自动配对）
    for txn in transactions:
        if txn.id is None or txn.refund_of_transaction_id is None:
            continue
        if txn.refund_link_suppressed:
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
    if not incomes:
        pairs.sort(key=lambda pair: pair.refund_id)
        return pairs

    candidate_index = _ExpenseCandidateIndex(expenses, incomes)

    # 2. 订单号派生关系：确定性配对，不受时间窗口/商户名称差异限制
    for refund in incomes:
        if refund.id is None or refund.id in used_refunds or refund.refund_link_suppressed:
            continue
        expense = candidate_index.derived_candidate(refund, remaining)
        if expense is not None and expense.id is not None:
            used_refunds.add(refund.id)
            remaining[expense.id] = max(0, remaining[expense.id] - refund.amount_cents)
            pairs.append(RefundPair(original_id=expense.id, refund_id=refund.id))

    # 3. 自动匹配兜底：金额不超过剩余可退额 + 商户相等/全额包含 + 硬性时间上限
    for refund in incomes:
        if refund.id is None or refund.id in used_refunds or refund.refund_link_suppressed:
            continue
        best: tuple[tuple[int, int, int, int, int], Transaction] | None = None
        for expense in candidate_index.auto_candidates(refund, window):
            if expense.id is None:
                continue
            leftover = remaining.get(expense.id, 0)
            if leftover <= 0 or refund.amount_cents > leftover:
                continue
            if not _is_auto_pairable(expense, refund, leftover, window):
                continue
            delta = refund.occurred_at - expense.occurred_at
            # 优先刚好抵完剩余金额、其次同商户精确匹配、再窗口内、时间与 id 稳定排序
            score = (
                0 if refund.amount_cents == leftover else 1,
                0 if _merchant_matches(expense, refund) else 1,
                0 if delta <= window else 1,
                int(delta.total_seconds()),
                expense.id,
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


def aggregate_refund_excess(
    transactions: Sequence[Transaction],
    refund_pairs: Sequence[RefundPair],
    window: timedelta = DEFAULT_REFUND_WINDOW,
) -> dict[int, int]:
    """按原单归集「退款金额超过原单、未计入实际花费抵扣」的金额。

    包含两类：
    1. 已建立关联（显式/自动）但累计退款超过原单金额的部分；
    2. 同商户、时间窗口内、金额与退款语义可信，但因剩余可退额度不足而未配对的退款，
       用于向用户显式提示「退款超过原单」，避免被静默忽略。
    """
    by_id = {txn.id: txn for txn in transactions if txn.id is not None}
    expenses = [t for t in transactions if t.direction is Direction.EXPENSE and t.id is not None]
    raw_totals: dict[int, int] = {}
    used_refunds: set[int] = set()

    for pair in refund_pairs:
        original = by_id.get(pair.original_id)
        refund = by_id.get(pair.refund_id)
        if original is None or refund is None or original.id is None:
            continue
        if original.direction is not Direction.EXPENSE:
            continue
        if refund.direction is not Direction.INCOME:
            continue
        if pair.refund_id in used_refunds:
            continue
        used_refunds.add(pair.refund_id)
        raw_totals[original.id] = raw_totals.get(original.id, 0) + refund.amount_cents

    # 未配对但看起来像退款的收入（例如第二笔退款超过剩余可退额被跳过）
    unmatched_incomes = sorted(
        (
            t
            for t in transactions
            if t.direction is Direction.INCOME
            and t.id is not None
            and t.id not in used_refunds
            and not t.refund_link_suppressed
            and t.refund_of_transaction_id is None
        ),
        key=lambda t: (t.occurred_at, t.id or 0),
    )
    if unmatched_incomes and expenses:
        index = _ExpenseCandidateIndex(expenses, unmatched_incomes)
        used_expenses_for_excess: set[int] = set()
        for income in unmatched_incomes:
            best: tuple[tuple[int, int, int], Transaction] | None = None
            for expense in index.auto_candidates(income, window):
                if expense.id is None or expense.id in used_expenses_for_excess:
                    continue
                if income.amount_cents > expense.amount_cents:
                    continue
                if not _partial_amount_credible(
                    income.amount_cents, expense.amount_cents, income
                ):
                    continue
                delta = income.occurred_at - expense.occurred_at
                score = (
                    0 if _merchant_matches(expense, income) else 1,
                    0 if delta <= window else 1,
                    int(delta.total_seconds()),
                )
                if best is None or score < best[0]:
                    best = (score, expense)
            if best is not None and best[1].id is not None:
                expense = best[1]
                used_expenses_for_excess.add(expense.id)
                raw_totals[expense.id] = raw_totals.get(expense.id, 0) + income.amount_cents

    excess: dict[int, int] = {}
    for original_id, raw in raw_totals.items():
        original = by_id.get(original_id)
        if original is None:
            continue
        over = max(0, raw - original.amount_cents)
        if over > 0:
            excess[original_id] = over
    return excess
