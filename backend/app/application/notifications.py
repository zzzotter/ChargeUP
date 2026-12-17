"""账期变更通知：交易写入后触发预算复核等副作用，失败不阻塞主流程。"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Sequence
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.application.periods import period_of
from app.domain.entities import Transaction
from app.domain.enums import Direction
from app.domain.services.refunds import DEFAULT_REFUND_WINDOW, detect_refund_pairs

LOGGER = logging.getLogger(__name__)

PeriodHook = Callable[[str], None]


def linked_original_moments(
    transactions: Sequence[Transaction],
    changed_ids: Iterable[int | None],
    window: timedelta = DEFAULT_REFUND_WINDOW,
) -> list[datetime]:
    """退款变更时返回被退款原单的发生时间，用于同步复核原单所在账期的预算。

    实际花费按原单归集退款，跨账期退款会改变原单账期的实际花费，
    因此账期通知不能只覆盖退款自身所在账期。
    """
    ids = {int(item) for item in changed_ids if item is not None}
    if not ids:
        return []
    pairs = detect_refund_pairs(transactions, window)
    originals = {
        txn.id: txn
        for txn in transactions
        if txn.id is not None and txn.direction is Direction.EXPENSE
    }
    moments: list[datetime] = []
    for pair in pairs:
        if pair.refund_id not in ids:
            continue
        original = originals.get(pair.original_id)
        if original is not None:
            moments.append(original.occurred_at)
    return moments


def notify_periods(
    hooks: Sequence[PeriodHook],
    moments: Iterable[datetime],
    tz: ZoneInfo,
    start_day: int = 1,
) -> None:
    periods = {period_of(moment, tz, start_day) for moment in moments}
    for period in sorted(periods):
        for hook in hooks:
            try:
                hook(period)
            except Exception:  # pragma: no cover - 副作用失败不得影响记账主流程
                LOGGER.exception("账期 %s 的后续处理失败", period)
