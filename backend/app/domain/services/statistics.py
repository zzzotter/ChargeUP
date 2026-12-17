"""月度统计（SRS F-P0-03 / F-P0-05；总额法 + 消费口径实际花费）。

统计口径（BE-07 / 文件一 §2.2 / 12.17 口径调整）：
1. 排除 direction = TRANSFER（转账 / 不计收支 / 从未扣款的关闭单），转账笔数单独统计；
2. **总额法**：真实支出全额计入总支出（含后来被退款的订单），真实退款计入总收入，
   不再把「退款对」双方从统计里剔除；
3. **实际花费**（actualExpense）：消费口径，每笔支出减去归集到它的全部实际退款，
   退款可来自任意账期、累计以原单金额为上限，转账与普通收入不计；用于预算与预警；
4. 净结余 = 总支出 − 总收入，表示现金流上的净流出，不用于预算；
5. 分类分布与柱状趋势基于同一份总支出，保证与图表、人工核对一致；
6. 账期边界支持自定义「账单起始日」（1–28，默认 1 等价自然月，BE-06）。
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.domain.entities import Transaction
from app.domain.enums import Direction
from app.domain.services.refunds import RefundPair, aggregate_refund_excess, aggregate_refund_totals
from app.domain.time import as_utc

_PERIOD_RE = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")


@dataclass(frozen=True)
class CategorySlice:
    category_id: int | None
    category_name: str
    total_cents: int
    count: int
    share_bps: int


@dataclass(frozen=True)
class DailyPoint:
    day: date
    expense_cents: int
    expense_count: int


@dataclass(frozen=True)
class MonthlyReport:
    period: str
    expense_cents: int
    income_cents: int
    refund_cents: int
    transfer_excluded_cents: int
    refunded_expense_cents: int
    counted_transactions: int
    refund_pair_count: int
    # 消费口径：支出扣除归集到各原单的全部实际退款后的金额（转账不计）
    actual_expense_cents: int = 0
    # 退款超过原单、未计入消费抵扣的金额与原单数量（G3）
    refund_excess_cents: int = 0
    refund_excess_count: int = 0
    # 计入总收入的退款笔数（总额法下不再剔除退款）
    refund_income_count: int = 0
    transfer_count: int = 0
    by_category: tuple[CategorySlice, ...] = field(default_factory=tuple)
    daily: tuple[DailyPoint, ...] = field(default_factory=tuple)

    @property
    def refund_excluded_count(self) -> int:
        """兼容旧字段名：语义为计入总收入的退款笔数。"""
        return self.refund_income_count


def _validate_start_day(start_day: int) -> int:
    if isinstance(start_day, bool) or not isinstance(start_day, int) or not 1 <= start_day <= 28:
        raise ValueError("账单起始日必须在 1 到 28 之间")
    return start_day


def period_bounds(
    period: str, tzinfo: ZoneInfo, start_day: int = 1
) -> tuple[datetime, datetime]:
    """返回账期（按用户时区）的 [起, 止) UTC 时间。

    period 主标识仍为 YYYY-MM；start_day=1 时等价于自然月，
    否则为「本月起始日 至 下月起始日前一天」。
    """
    match = _PERIOD_RE.match(period or "")
    if not match:
        raise ValueError("period 必须为 YYYY-MM")
    _validate_start_day(start_day)
    year, month = int(match.group(1)), int(match.group(2))
    start = datetime(year, month, start_day, tzinfo=tzinfo)
    if month == 12:
        end = datetime(year + 1, 1, start_day, tzinfo=tzinfo)
    else:
        end = datetime(year, month + 1, start_day, tzinfo=tzinfo)
    return as_utc(start), as_utc(end)


def _period_days(period: str, start_day: int) -> list[date]:
    """账期覆盖的本地自然日列表（与 period_bounds 的 [起, 止) 对齐）。"""
    year, month = int(period[:4]), int(period[5:7])
    current = date(year, month, start_day)
    if month == 12:
        end = date(year + 1, 1, start_day)
    else:
        end = date(year, month + 1, start_day)
    days: list[date] = []
    while current < end:
        days.append(current)
        current += timedelta(days=1)
    return days


def build_monthly_report(
    *,
    period: str,
    transactions: Sequence[Transaction],
    refund_pairs: Sequence[RefundPair],
    category_names: Mapping[int | None, str],
    tzinfo: ZoneInfo,
    start_day: int = 1,
    refund_totals_by_original: Mapping[int, int] | None = None,
    refund_excess_by_original: Mapping[int, int] | None = None,
) -> MonthlyReport:
    _validate_start_day(start_day)
    # 退款对只用来标注「这笔收入是退款」，不再参与总额法剔除（总额法）
    refund_ids = {pair.refund_id for pair in refund_pairs}
    original_ids = {pair.original_id for pair in refund_pairs}
    # 实际花费：优先使用应用层基于全量交易与全局配对构建的原单→累计退款映射；
    # 未传入时退化为按当前入参交易与退款对推导，兼容既有直接调用。
    if refund_totals_by_original is None:
        refund_totals_by_original = aggregate_refund_totals(transactions, refund_pairs)
    if refund_excess_by_original is None:
        refund_excess_by_original = aggregate_refund_excess(transactions, refund_pairs)

    expense_cents = 0
    actual_expense_cents = 0
    refund_excess_cents = 0
    refund_excess_count = 0
    income_cents = 0
    refund_cents = 0
    refunded_expense_cents = 0
    transfer_cents = 0
    transfer_count = 0
    refund_income_count = 0
    counted = 0
    by_category: dict[int | None, list[int]] = {}
    daily: dict[date, list[int]] = {}

    for txn in transactions:
        if txn.direction is Direction.TRANSFER:
            transfer_cents += txn.amount_cents
            transfer_count += 1
            continue
        if txn.direction is Direction.INCOME:
            # 总额法：真实退款计入总收入，不再剔除配对双方
            income_cents += txn.amount_cents
            if (txn.id is not None and txn.id in refund_ids) or (
                txn.refund_of_transaction_id is not None
            ):
                refund_cents += txn.amount_cents
                refund_income_count += 1
            continue

        # 支出：总额法下全额计入，即使它后来被退款
        expense_cents += txn.amount_cents
        refunded = (
            min(txn.amount_cents, max(0, refund_totals_by_original.get(txn.id, 0)))
            if txn.id is not None
            else 0
        )
        actual_expense_cents += txn.amount_cents - refunded
        excess = (
            max(0, refund_excess_by_original.get(txn.id, 0))
            if txn.id is not None
            else 0
        )
        if excess:
            refund_excess_cents += excess
            refund_excess_count += 1
        if txn.id is not None and txn.id in original_ids:
            refunded_expense_cents += txn.amount_cents
        counted += 1
        bucket = by_category.setdefault(txn.category_id, [0, 0])
        bucket[0] += txn.amount_cents
        bucket[1] += 1
        day = txn.occurred_at.astimezone(tzinfo).date()
        slot = daily.setdefault(day, [0, 0])
        slot[0] += txn.amount_cents
        slot[1] += 1

    slices = []
    for category_id, (total, count) in by_category.items():
        share = (total * 10000) // expense_cents if expense_cents else 0
        name = category_names.get(category_id) or "未分类"
        slices.append(
            CategorySlice(
                category_id=category_id,
                category_name=name,
                total_cents=total,
                count=count,
                share_bps=share,
            )
        )
    slices.sort(key=lambda item: (-item.total_cents, item.category_name))

    points = []
    for day in _period_days(period, start_day):
        totals = daily.get(day, [0, 0])
        points.append(DailyPoint(day=day, expense_cents=totals[0], expense_count=totals[1]))

    return MonthlyReport(
        period=period,
        expense_cents=expense_cents,
        income_cents=income_cents,
        refund_cents=refund_cents,
        transfer_excluded_cents=transfer_cents,
        refunded_expense_cents=refunded_expense_cents,
        counted_transactions=counted,
        refund_pair_count=len(refund_pairs),
        actual_expense_cents=actual_expense_cents,
        refund_excess_cents=refund_excess_cents,
        refund_excess_count=refund_excess_count,
        refund_income_count=refund_income_count,
        transfer_count=transfer_count,
        by_category=tuple(slices),
        daily=tuple(points),
    )
