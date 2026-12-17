"""账单文件导入与截图候选入账用例。

幂等口径（SRS F-P0-02）：基于 (source, external_id) 判重；
文件内重复行与库内已存在单号都计入 duplicated，不产生重复流水。
每次导入都会落一条 ImportRecord，供导入历史与报告详情使用。
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from datetime import timedelta
from time import perf_counter
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError

from app.application.categorization import auto_categorize
from app.application.dto import (
    ImportReportData,
    ScreenshotImportResult,
    ScreenshotRow,
)
from app.application.notifications import PeriodHook, linked_original_moments, notify_periods
from app.application.periods import start_day_of
from app.application.transactions import TransactionService
from app.domain.entities import ImportFailure, ImportRecord, Transaction
from app.domain.enums import Direction, Source
from app.domain.errors import ConflictError, NotFoundError
from app.domain.ports.clock import Clock
from app.domain.ports.repositories import UnitOfWork
from app.domain.services.csv_parser import parse_bill
from app.domain.services.refunds import detect_refund_pairs

LOGGER = logging.getLogger(__name__)

_MAX_FILENAME_LENGTH = 255


def sanitize_import_filename(raw: str | None) -> str:
    """账单文件名只保留 basename，去除控制字符并截断到 255 字符（保留扩展名）。"""
    value = (raw or "").replace("\\", "/").strip()
    name = value.rsplit("/", 1)[-1].strip()
    name = "".join(char for char in name if char >= " " and char != "\x7f").strip()
    if not name:
        return "upload.csv"
    if len(name) > _MAX_FILENAME_LENGTH:
        dot = name.rfind(".")
        extension = name[dot:] if 0 < dot and len(name) - dot <= 16 else ""
        stem = name[:dot] if extension else name
        keep = max(1, _MAX_FILENAME_LENGTH - len(extension))
        name = f"{stem[:keep]}{extension}"
    return name


class ImportService:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        clock: Clock,
        tz: ZoneInfo,
        on_change: Sequence[PeriodHook] = (),
        transactions: TransactionService | None = None,
        refund_window_days: int = 7,
        start_day: Callable[[], int] | None = None,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._tz = tz
        self._on_change = tuple(on_change)
        self._transactions = transactions
        self._refund_window = timedelta(days=refund_window_days)
        self._start_day_resolver = start_day

    def _billing_start_day(self) -> int:
        if self._start_day_resolver is not None:
            return self._start_day_resolver()
        with self._uow_factory() as uow:
            return start_day_of(uow.settings.get())

    def import_bill(
        self,
        filename: str,
        content: bytes,
        *,
        source: Source | None = None,
    ) -> ImportReportData:
        """CSV / XLSX / XLSM 自动识别；source 显式指定时优先采用，未指定时按内容探测（默认支付宝）。"""
        started = perf_counter()
        filename = sanitize_import_filename(filename)
        parsed = parse_bill(
            content, tzinfo=self._tz, default_source=Source.ALIPAY, explicit_source=source
        )

        with self._uow_factory() as uow:
            now = self._clock.now()
            candidates, duplicates = self._build_candidates(uow, parsed, now)
            record = self._build_record(filename, parsed, len(candidates), duplicates, now)
            record_id, saved_candidates = self._persist_import(uow, candidates, record, now)

        # 提交完成后再计时，避免重复导入等场景 durationMs 恒为 0
        duration_ms = max(1, int((perf_counter() - started) * 1000))
        if record_id is not None:
            with self._uow_factory() as uow:
                uow.imports.update_duration(record_id, duration_ms)
                uow.commit()

        if candidates:
            self._log_and_notify(filename, parsed, candidates, duplicates, saved_candidates)

        return ImportReportData(
            import_id=record_id or 0,
            filename=filename,
            source=parsed.source,
            encoding=parsed.encoding,
            recognized=len(candidates) + duplicates,
            skipped_header_rows=parsed.skipped_lines,
            duplicated=duplicates,
            failed=parsed.rejected_total,
            created=len(candidates),
            duration_ms=duration_ms,
            failures=record.failures,
        )

    @staticmethod
    def _build_candidates(
        uow: UnitOfWork, parsed, now
    ) -> tuple[list[Transaction], int]:
        known = uow.transactions.existing_external_ids(
            parsed.source, [row.external_id for row in parsed.rows]
        )
        seen: set[str] = set()
        candidates: list[Transaction] = []
        duplicates = 0
        for row in parsed.rows:
            if row.external_id in known or row.external_id in seen:
                duplicates += 1
                continue
            seen.add(row.external_id)
            decision = (
                auto_categorize(uow, row.merchant, row.direction)
                if row.direction is not Direction.TRANSFER
                else None
            )
            candidates.append(
                Transaction(
                    source=parsed.source,
                    external_id=row.external_id,
                    amount_cents=row.amount_cents,
                    direction=row.direction,
                    occurred_at=row.occurred_at,
                    merchant=row.merchant,
                    note=row.note,
                    category_id=decision.category_id if decision else None,
                    category_source=decision.source if decision else None,
                    created_at=now,
                    updated_at=now,
                )
            )
        return candidates, duplicates

    @staticmethod
    def _build_record(
        filename: str, parsed, created: int, duplicates: int, now
    ) -> ImportRecord:
        return ImportRecord(
            filename=filename,
            source=parsed.source,
            encoding=parsed.encoding,
            recognized=created + duplicates,
            skipped_header_rows=parsed.skipped_lines,
            duplicated=duplicates,
            failed=parsed.rejected_total,
            created=created,
            duration_ms=0,
            failures=tuple(
                ImportFailure(row_number=issue.line_no, reason=issue.detail, raw=issue.raw)
                for issue in parsed.issues
            ),
            created_at=now,
        )

    def _persist_import(
        self,
        uow: UnitOfWork,
        candidates: Sequence[Transaction],
        record: ImportRecord,
        now,
    ) -> tuple[int | None, list[Transaction]]:
        try:
            saved_candidates: list[Transaction] = []
            if candidates:
                saved_candidates = uow.transactions.add_many(candidates)
                self._link_refunds(uow, saved_candidates, now)
            saved_record = uow.imports.add(record)
            record_id = saved_record.id
            uow.commit()
            return record_id, saved_candidates
        except IntegrityError as exc:
            # 与另一并发导入撞上同一 (source, external_id)：提示重试而非 500
            raise ConflictError("导入与另一请求发生单号冲突，请稍后重试") from exc

    def _log_and_notify(
        self,
        filename: str,
        parsed,
        candidates: Sequence[Transaction],
        duplicates: int,
        saved_candidates: Sequence[Transaction] = (),
    ) -> None:
        LOGGER.info(
            "账单导入完成 file=%s source=%s created=%d duplicates=%d failed=%d",
            filename,
            parsed.source.value,
            len(candidates),
            duplicates,
            parsed.rejected_total,
        )
        moments = [txn.occurred_at for txn in candidates]
        if saved_candidates and self._on_change:
            with self._uow_factory() as uow:
                scope = uow.transactions.list_all()
            moments.extend(
                linked_original_moments(scope, [txn.id for txn in saved_candidates])
            )
        notify_periods(
            self._on_change,
            moments,
            self._tz,
            self._billing_start_day(),
        )

    def _link_refunds(
        self, uow: UnitOfWork, saved_candidates: Sequence[Transaction], now
    ) -> None:
        """把新导入的退款流水与原支出建立 refund_of_transaction_id 关联。

        退款可能跨月甚至更久才到账，订单号派生关系也不受时间窗口限制，
        因此这里取全量未删除交易参与配对，时间窗口仅作为启发式匹配的优先级参考。
        """
        if not saved_candidates:
            return
        scope = uow.transactions.list_all()
        self._apply_refund_links(uow, scope, saved_candidates, now)

    def _apply_refund_links(
        self,
        uow: UnitOfWork,
        scope: Sequence[Transaction],
        saved_candidates: Sequence[Transaction],
        now,
    ) -> None:
        pairs = detect_refund_pairs(scope, self._refund_window)
        if not pairs:
            return
        by_id = {txn.id: txn for txn in scope if txn.id is not None}
        saved_ids = {txn.id for txn in saved_candidates if txn.id is not None}
        for pair in pairs:
            if pair.original_id not in saved_ids and pair.refund_id not in saved_ids:
                continue
            refund = by_id.get(pair.refund_id)
            if refund is None:
                continue
            if refund.refund_of_transaction_id == pair.original_id:
                continue
            refund.refund_of_transaction_id = pair.original_id
            refund.updated_at = now
            uow.transactions.update(refund)

    def create_screenshot_candidates(
        self,
        rows: Sequence[ScreenshotRow],
        skipped_client_ids: Sequence[str] = (),
    ) -> ScreenshotImportResult:
        if self._transactions is None:  # pragma: no cover - 装配错误
            raise RuntimeError("截图入账需要 TransactionService")
        return self._transactions.create_screenshot(rows, skipped_client_ids)

    def list_imports(
        self, *, page: int = 1, page_size: int = 20
    ) -> tuple[list[ImportRecord], int]:
        with self._uow_factory() as uow:
            return uow.imports.search(limit=page_size, offset=(page - 1) * page_size)

    def report(self, import_id: int) -> ImportReportData:
        with self._uow_factory() as uow:
            record = uow.imports.get(import_id)
        if record is None:
            raise NotFoundError(f"导入记录 {import_id} 不存在")
        return ImportReportData(
            import_id=record.id or import_id,
            filename=record.filename,
            source=record.source,
            encoding=record.encoding,
            recognized=record.recognized,
            skipped_header_rows=record.skipped_header_rows,
            duplicated=record.duplicated,
            failed=record.failed,
            created=record.created,
            duration_ms=record.duration_ms,
            failures=record.failures,
        )
