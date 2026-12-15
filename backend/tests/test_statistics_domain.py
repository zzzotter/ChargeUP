from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.application.periods import period_of
from app.domain.entities import Transaction
from app.domain.enums import Direction, Source
from app.domain.services.refunds import RefundPair
from app.domain.services.statistics import build_monthly_report, period_bounds

TZ = ZoneInfo("Asia/Shanghai")
BASE = datetime(2026, 11, 1, 4, 0, tzinfo=UTC)


def make(
    txn_id: int,
    cents: int,
    direction: Direction,
    days: float = 0,
    category_id: int | None = None,
    merchant: str = "商户",
) -> Transaction:
    return Transaction(
        id=txn_id,
        source=Source.MANUAL,
        external_id=f"T{txn_id}",
        amount_cents=cents,
        direction=direction,
        occurred_at=BASE + timedelta(days=days),
        merchant=merchant,
        category_id=category_id,
    )


def test_period_bounds_are_utc_and_local_month():
    start, end = period_bounds("2026-11", TZ)
    assert start == datetime(2026, 10, 31, 16, 0, tzinfo=UTC)
    assert end == datetime(2026, 11, 30, 16, 0, tzinfo=UTC)


def test_monthly_report_gross_basis_and_excludes_transfer():
    transactions = [
        make(1, 3250, Direction.EXPENSE, days=0, category_id=1, merchant="星巴克"),
        make(2, 3250, Direction.INCOME, days=3, category_id=9, merchant="星巴克"),
        make(3, 19900, Direction.EXPENSE, days=4, category_id=2, merchant="淘宝"),
        make(4, 10000, Direction.TRANSFER, days=5),
    ]
    report = build_monthly_report(
        period="2026-11",
        transactions=transactions,
        refund_pairs=[RefundPair(original_id=1, refund_id=2)],
        category_names={1: "餐饮", 2: "购物", 9: "退款"},
        tzinfo=TZ,
    )

    # 总额法：原支出全额计入总支出，真实退款计入总收入
    assert report.expense_cents == 23150
    assert report.income_cents == 3250
    assert report.refund_cents == 3250
    assert report.refunded_expense_cents == 3250
    assert report.transfer_excluded_cents == 10000
    assert report.transfer_count == 1
    assert report.counted_transactions == 2
    assert report.refund_pair_count == 1
    # 退款笔数反映“计入收入的退款”
    assert report.refund_excluded_count == 1
    assert [item.category_name for item in report.by_category] == ["购物", "餐饮"]
    assert report.by_category[0].share_bps == 8596
    assert len(report.daily) == 30
    assert sum(point.expense_cents for point in report.daily) == report.expense_cents


def test_partial_refund_keeps_full_expense_and_counts_income():
    transactions = [
        make(1, 10000, Direction.EXPENSE, days=0, category_id=1, merchant="淘宝"),
        make(2, 4000, Direction.INCOME, days=2, merchant="淘宝"),
    ]
    report = build_monthly_report(
        period="2026-11",
        transactions=transactions,
        refund_pairs=[RefundPair(original_id=1, refund_id=2)],
        category_names={1: "购物"},
        tzinfo=TZ,
    )
    assert report.expense_cents == 10000
    assert report.income_cents == 4000
    assert report.expense_cents - report.income_cents == 6000


def test_closed_order_without_refund_counts_in_transfer():
    report = build_monthly_report(
        period="2026-11",
        transactions=[make(1, 5000, Direction.TRANSFER, days=0)],
        refund_pairs=[],
        category_names={},
        tzinfo=TZ,
    )
    assert report.expense_cents == 0
    assert report.income_cents == 0
    assert report.transfer_count == 1
    assert report.transfer_excluded_cents == 5000


def test_period_bounds_custom_start_day():
    start, end = period_bounds("2026-11", TZ, start_day=15)
    # 2026-11-15 00:00 Asia/Shanghai -> 2026-11-14 16:00 UTC
    assert start == datetime(2026, 11, 14, 16, 0, tzinfo=UTC)
    # 2026-12-15 00:00 Asia/Shanghai -> 2026-12-14 16:00 UTC
    assert end == datetime(2026, 12, 14, 16, 0, tzinfo=UTC)
    # 默认起始日与改造前的自然月一致
    assert period_bounds("2026-11", TZ, start_day=1) == period_bounds("2026-11", TZ)


def test_period_of_respects_start_day():
    assert period_of(datetime(2026, 11, 10, 12, tzinfo=TZ), TZ) == "2026-11"
    assert period_of(datetime(2026, 11, 10, 12, tzinfo=TZ), TZ, start_day=15) == "2026-10"
    assert period_of(datetime(2026, 11, 15, 0, 0, tzinfo=TZ), TZ, start_day=15) == "2026-11"
    # 跨年归属上一年 12 月账期
    assert period_of(datetime(2026, 1, 5, 12, tzinfo=TZ), TZ, start_day=15) == "2025-12"


def test_monthly_daily_points_follow_custom_start_day():
    report = build_monthly_report(
        period="2026-11",
        transactions=[],
        refund_pairs=[],
        category_names={},
        tzinfo=TZ,
        start_day=15,
    )
    assert report.daily[0].day == date(2026, 11, 15)
    assert report.daily[-1].day == date(2026, 12, 14)
    assert len(report.daily) == 30


def test_uncategorized_slice_is_named():
    report = build_monthly_report(
        period="2026-11",
        transactions=[make(1, 1200, Direction.EXPENSE, category_id=None)],
        refund_pairs=[],
        category_names={},
        tzinfo=TZ,
    )
    assert report.by_category[0].category_name == "未分类"
    assert report.by_category[0].category_id is None


def test_empty_month():
    report = build_monthly_report(
        period="2026-02",
        transactions=[],
        refund_pairs=[],
        category_names={},
        tzinfo=TZ,
    )
    assert report.expense_cents == 0
    assert report.by_category == ()
    assert len(report.daily) == 28
