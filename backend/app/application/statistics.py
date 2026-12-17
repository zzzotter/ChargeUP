"""统计用例：总额法口径（真实退款计入收入，转账/中性不计收支），供仪表盘卡片使用。

月度汇总同时输出消费口径的实际花费（actualExpense）：
基于全量未删除交易与全局退款配对构建「原单→累计实际退款」映射，
跨账期退款仍冲减原单所在账期的实际花费。预算进度与预警使用实际花费。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from zoneinfo import ZoneInfo

from app.application.dto import CategoryStat, MonthlyTrendPoint, StatsSummaryData
from app.application.periods import month_bounds, period_of, start_day_of
from app.domain.errors import ValidationError
from app.domain.ports.clock import Clock
from app.domain.ports.repositories import TransactionFilter, UnitOfWork
from app.domain.services.refunds import aggregate_refund_totals, detect_refund_pairs
from app.domain.services.statistics import MonthlyReport, build_monthly_report

DEFAULT_REFUND_WINDOW_DAYS = 7


def _shift_period(period: str, delta: int) -> str:
    year, month = int(period[:4]), int(period[5:7])
    ordinal = year * 12 + (month - 1) + delta
    return f"{ordinal // 12:04d}-{ordinal % 12 + 1:02d}"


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

    def _current_start_day(self) -> int:
        if self._start_day_resolver is not None:
            return self._start_day_resolver()
        with self._uow_factory() as uow:
            return start_day_of(uow.settings.get())

    def monthly(self, period: str) -> MonthlyReport:
        with self._uow_factory() as uow:
            start_day = start_day_of(uow.settings.get())
            try:
                start, end = month_bounds(period, self._tz, start_day)
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc
            # 加载全部未删除交易参与退款配对：长间隔/跨月退款不再受固定窗口限制
            scope = uow.transactions.list_all()
            categories = {category.id: category.name for category in uow.categories.list()}

        period_transactions = [txn for txn in scope if start <= txn.occurred_at < end]
        pairs = detect_refund_pairs(scope, self._window)
        # 退款金额必须从全量交易解析：跨账期退款也要冲减原单所在账期的实际花费
        refund_totals = aggregate_refund_totals(scope, pairs)

        return build_monthly_report(
            period=period,
            transactions=period_transactions,
            refund_pairs=pairs,
            category_names=categories,
            tzinfo=self._tz,
            start_day=start_day,
            refund_totals_by_original=refund_totals,
        )

    def expense_total(self, period: str) -> int:
        """总额法总支出（报表/分类/趋势口径）。"""
        return self.monthly(period).expense_cents

    def actual_expense_total(self, period: str) -> int:
        """消费口径的实际花费（预算进度与预警的唯一消耗基数）。"""
        return self.monthly(period).actual_expense_cents

    # -------------------------------------------------------------- 契约端点

    def summary(self, period: str) -> StatsSummaryData:
        report = self.monthly(period)
        with self._uow_factory() as uow:
            start_day = start_day_of(uow.settings.get())
            try:
                start, end = month_bounds(period, self._tz, start_day)
            except ValueError as exc:  # pragma: no cover - monthly 已校验
                raise ValidationError(str(exc)) from exc
            _, uncategorized = uow.transactions.search(
                TransactionFilter(
                    start=start,
                    end=end,
                    uncategorized=True,
                    include_transfers=False,
                    limit=1,
                )
            )
            _, duplicate = uow.transactions.search(
                TransactionFilter(
                    start=start,
                    end=end,
                    duplicate_only=True,
                    include_transfers=False,
                    limit=1,
                )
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
        )

    def trend(self, months: int = 6, end_period: str | None = None) -> list[MonthlyTrendPoint]:
        months = max(1, min(int(months), 24))
        current = end_period or period_of(
            self._clock.now(), self._tz, self._current_start_day()
        )
        periods = [_shift_period(current, -offset) for offset in range(months - 1, -1, -1)]
        return [
            MonthlyTrendPoint(month=period, expense_cents=self.monthly(period).expense_cents)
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
