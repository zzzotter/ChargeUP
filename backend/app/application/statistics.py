"""统计用例：总额法口径（真实退款计入收入，转账/中性不计收支），供仪表盘卡片使用。

月度汇总同时输出消费口径的实际花费（actualExpense）：
基于全量未删除交易与全局退款配对构建「原单→累计实际退款」映射，
跨账期退款仍冲减原单所在账期的实际花费。预算进度与预警使用实际花费。

性能：月度趋势一次加载全量交易与退款配对后按月复用（O1）；
响应附带账期实际起止日期与超额退款提示（O2/G3）。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import timedelta
from zoneinfo import ZoneInfo

from app.application.dto import CategoryStat, MonthlyTrendPoint, StatsSummaryData
from app.application.periods import month_bounds, period_of, start_day_of
from app.domain.entities import Transaction
from app.domain.enums import Direction
from app.domain.errors import ValidationError
from app.domain.ports.clock import Clock
from app.domain.ports.repositories import UnitOfWork
from app.domain.services.refunds import (
    aggregate_refund_excess,
    aggregate_refund_totals,
    detect_refund_pairs,
)
from app.domain.services.statistics import MonthlyReport, build_monthly_report

DEFAULT_REFUND_WINDOW_DAYS = 7


def _shift_period(period: str, delta: int) -> str:
    year, month = int(period[:4]), int(period[5:7])
    ordinal = year * 12 + (month - 1) + delta
    return f"{ordinal // 12:04d}-{ordinal % 12 + 1:02d}"


def _format_yuan(cents: int) -> str:
    return f"{(cents or 0) / 100:.2f}"


class StatisticsService:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        tz: ZoneInfo,
        clock: Clock,
        refund_window_days: int = DEFAULT_REFUND_WINDOW_DAYS,
        start_day: Callable[[], int] | None = None,
    ) -> None:
        self._uow_factory = uow_factory
        self._tz = tz
        self._clock = clock
        self._window = timedelta(days=refund_window_days)
        self._start_day_resolver = start_day

    # ------------------------------------------------------------------ 数据加载

    def _load_dataset(self) -> tuple[int, dict[int, str], list[Transaction]]:
        with self._uow_factory() as uow:
            start_day = start_day_of(uow.settings.get())
            scope = uow.transactions.list_all()
            categories = {category.id: category.name for category in uow.categories.list()}
        return start_day, categories, scope

    def _build_reports(
        self,
        periods: Sequence[str],
        *,
        start_day: int,
        categories: dict[int, str],
        scope: Sequence[Transaction],
    ) -> dict[str, MonthlyReport]:
        pairs = detect_refund_pairs(scope, self._window)
        refund_totals = aggregate_refund_totals(scope, pairs)
        refund_excess = aggregate_refund_excess(scope, pairs, self._window)
        reports: dict[str, MonthlyReport] = {}
        for period in periods:
            try:
                start, end = month_bounds(period, self._tz, start_day)
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc
            period_transactions = [txn for txn in scope if start <= txn.occurred_at < end]
            reports[period] = build_monthly_report(
                period=period,
                transactions=period_transactions,
                refund_pairs=pairs,
                category_names=categories,
                tzinfo=self._tz,
                start_day=start_day,
                refund_totals_by_original=refund_totals,
                refund_excess_by_original=refund_excess,
            )
        return reports

    def monthly(self, period: str) -> MonthlyReport:
        start_day, categories, scope = self._load_dataset()
        return self._build_reports(
            [period], start_day=start_day, categories=categories, scope=scope
        )[period]

    def expense_total(self, period: str) -> int:
        """总额法总支出（报表/分类/趋势口径）。"""
        return self.monthly(period).expense_cents

    def actual_expense_total(self, period: str) -> int:
        """消费口径的实际花费（预算进度与预警的唯一消耗基数）。"""
        return self.monthly(period).actual_expense_cents

    # -------------------------------------------------------------- 契约端点

    def summary(self, period: str) -> StatsSummaryData:
        start_day, categories, scope = self._load_dataset()
        report = self._build_reports(
            [period], start_day=start_day, categories=categories, scope=scope
        )[period]
        try:
            start, end = month_bounds(period, self._tz, start_day)
        except ValueError as exc:  # pragma: no cover - _build_reports 已校验
            raise ValidationError(str(exc)) from exc
        period_transactions = [
            txn
            for txn in scope
            if start <= txn.occurred_at < end and txn.direction is not Direction.TRANSFER
        ]
        uncategorized = sum(1 for txn in period_transactions if txn.category_id is None)
        duplicate = sum(1 for txn in period_transactions if txn.is_duplicate)
        period_start = start.astimezone(self._tz).date()
        period_end = (end.astimezone(self._tz).date() - timedelta(days=1))
        warnings: list[str] = []
        if report.refund_excess_cents:
            warnings.append(
                "退款超过原单，超出部分 "
                f"{_format_yuan(report.refund_excess_cents)} 元未计入消费抵扣"
            )
        return StatsSummaryData(
            month=period,
            total_expense_cents=report.expense_cents,
            total_income_cents=report.income_cents,
            actual_expense_cents=report.actual_expense_cents,
            refund_income_count=report.refund_income_count,
            excluded_transfer_count=report.transfer_count,
            uncategorized_count=int(uncategorized),
            duplicate_count=int(duplicate),
            # 净结余 = 总支出 − 总收入（现金流口径，保留既有字段名）
            net_balance_cents=report.expense_cents - report.income_cents,
            period_start=period_start,
            period_end=period_end,
            refund_excess_cents=report.refund_excess_cents,
            refund_excess_count=report.refund_excess_count,
            warnings=tuple(warnings),
        )

    def trend(self, months: int = 6, end_period: str | None = None) -> list[MonthlyTrendPoint]:
        months = max(1, min(int(months), 24))
        start_day, categories, scope = self._load_dataset()
        current = end_period or period_of(self._clock.now(), self._tz, start_day)
        periods = [_shift_period(current, -offset) for offset in range(months - 1, -1, -1)]
        reports = self._build_reports(
            periods, start_day=start_day, categories=categories, scope=scope
        )
        return [
            MonthlyTrendPoint(month=period, expense_cents=reports[period].expense_cents)
            for period in periods
        ]

    def categories(self, period: str) -> list[CategoryStat]:
        report = self.monthly(period)
        total = report.expense_cents
        result = []
        for item in report.by_category:
            ratio = round(item.total_cents / total, 4) if total else 0.0
            result.append(
                CategoryStat(
                    category_id=item.category_id,
                    name=item.category_name,
                    amount_cents=item.total_cents,
                    ratio=ratio,
                )
            )
        return result
