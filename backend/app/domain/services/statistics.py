"""月度统计（SRS F-P0-03 / F-P0-05；本轮改为总额法）。

统计口径（BE-07 / 文件一 §2.2）：
1. 排除 direction = TRANSFER（转账 / 不计收支），转账笔数单独统计；
2. **总额法**：真实支出全额计入总支出（含后来被退款的订单），真实退款计入总收入，
   不再把「退款对」双方从统计里剔除；
3. 净结余 = 总支出 − 总收入，表示用户实际承担的花费；
4. 分类分布与柱状趋势基于同一份总支出，保证与图表、人工核对一致；
5. 账期边界支持自定义「账单起始日」（1–28，默认 1 等价自然月，BE-06）。
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.domain.entities import Transaction
from app.domain.enums import Direction
from app.domain.services.refunds import RefundPair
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
    # 计入总收入那部分退款（Income 侧）的笔数与金额；旧字段名是「被剔除的退款笔数」
    refund_income_count: int = 0
    transfer_count: int = 0
    by_category: tuple[CategorySlice, ...] = field(default_factory=tuple)
    daily: tuple[DailyPoint, ...] = field(default_factory=tuple)


def period_bounds(
    period: str, tzinfo: ZoneInfo, start_day: int = 1
) -> tuple[datetime, datetime]:
    """返回该账期（按用户时区）的 [起, 止) UTC 时间。

    start_day = 1 时等价自然月；start_day = 15 时，2026-11 表示 [11-15, 12-15)。
    """
    match = _PERIOD_RE.match(period or "")
    if not match:
        raise ValueError("period 必须为 YYYY-MM")
    year, month = int(match.group(1)), int(match.group(2))
    day = min(max(1, int(start_day)), 28)
    start = datetime(year, month, day, tzinfo=tzinfo)
    if month == 12:
        end = datetime(year + 1, 1, day, tzinfo=tzinfo)
    else:
        end = datetime(year, month + 1, day, tzinfo=tzinfo)
    return as_utc(start), as_utc(end)


def build_monthly_report(
    *,
    period: str,
    transactions: Sequence[Transaction],
    refund_pairs: Sequence[RefundPair],
    category_names: Mapping[int | None, str],
    tzinfo: ZoneInfo,
    start_day: int = 1,
) -> MonthlyReport:
    # 退款对只用来标注「这笔收入是退款」，不再参与剔除（总额法）
    refund_income_ids = {
        pair.refund_id for pair in refund_pairs if pair.refund_id is not None
    }
    refunded_expense_ids = {
        pair.original_id for pair in refund_pairs if pair.original_id is not None
    }

    expense_cents = 0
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
            income_cents += txn.amount_cents
            if txn.id is not None and txn.id in refund_income_ids:
                refund_cents += txn.amount_cents
                refund_income_count += 1
            continue

        # 支出：总额法下全额计入，即使它后来被退款
        expense_cents += txn.amount_cents
        if txn.id is not None and txn.id in refunded_expense_ids:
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

    # 逐日趋势按账期边界展开（自定义起始日时不再是自然月）
    start_utc, end_utc = period_bounds(period, tzinfo, start_day)
    first_day = start_utc.astimezone(tzinfo).date()
    last_day = end_utc.astimezone(tzinfo).date()
    points = []
    for offset in range((last_day - first_day).days):
        day = first_day + timedelta(days=offset)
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
        refund_income_count=refund_income_count,
        transfer_count=transfer_count,
        by_category=tuple(slices),
        daily=tuple(points),
    )
