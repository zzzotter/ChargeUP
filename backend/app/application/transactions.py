"""交易用例：新建、列表、详情、编辑、软删除/恢复、批量归类、截图入账、收件箱。"""

from __future__ import annotations

import hashlib
import logging
from collections import defaultdict
from collections.abc import Callable, Sequence
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError

from app.application.categorization import auto_categorize, resolve_category
from app.application.dto import (
    BatchClassifyCommand,
    BatchClassifyResult,
    BatchFailure,
    CreateTransactionCommand,
    DuplicateProbe,
    ReclassifyResult,
    RowFailure,
    ScreenshotImportResult,
    ScreenshotRow,
    SuspectedDuplicate,
    UpdateTransactionCommand,
)
from app.application.notifications import PeriodHook, linked_original_moments, notify_periods
from app.application.periods import local_date, local_day_bounds, start_day_of, to_utc
from app.domain.entities import CategoryRule, Transaction
from app.domain.enums import CategorySource, Direction, Source
from app.domain.errors import (
    ConflictError,
    DomainError,
    DuplicateResourceError,
    HardDeleteForbidden,
    NotFoundError,
    ValidationError,
)
from app.domain.ports.clock import Clock
from app.domain.ports.repositories import TransactionFilter, UnitOfWork
from app.domain.services.categorization import normalize_text

LOGGER = logging.getLogger(__name__)

_MANUAL_PREFIX = "MAN-"
_IDEMPOTENT_PREFIX = "MAN-IDEM-"
_SCREENSHOT_PREFIX = "SCR-"


class TransactionService:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        clock: Clock,
        tz: ZoneInfo,
        on_change: Sequence[PeriodHook] = (),
        start_day: Callable[[], int] | None = None,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._tz = tz
        self._on_change = tuple(on_change)
        self._start_day_resolver = start_day

    # ------------------------------------------------------------------ 创建

    def _billing_start_day(self) -> int:
        if self._start_day_resolver is not None:
            return self._start_day_resolver()
        with self._uow_factory() as uow:
            return start_day_of(uow.settings.get())

    def _linked_original_moments(self, transaction_ids: Sequence[int | None]) -> list:
        ids = [item for item in transaction_ids if item is not None]
        if not ids:
            return []
        with self._uow_factory() as uow:
            scope = uow.transactions.list_all()
        return linked_original_moments(scope, ids)

    def create(self, command: CreateTransactionCommand) -> Transaction:
        return self.create_or_replay(command)[0]

    def create_or_replay(self, command: CreateTransactionCommand) -> tuple[Transaction, bool]:
        """返回 (交易, 是否幂等重放)；重放分支不触发账期通知。"""
        if command.amount_cents <= 0:
            raise ValidationError("金额必须大于 0")
        occurred_at = to_utc(command.occurred_at, self._tz)
        idempotency_key = (command.idempotency_key or "").strip()
        idempotent_external_id = self._idempotent_external_id(idempotency_key)
        with self._uow_factory() as uow:
            if idempotent_external_id is not None:
                existing = self._find_idempotent_replay(
                    uow, idempotent_external_id, command, occurred_at
                )
                if existing is not None:
                    return existing, True
            transaction = self._build_manual_transaction(
                uow, command, occurred_at, idempotent_external_id
            )
            saved, replayed = self._persist_manual_transaction(
                uow, transaction, idempotent_external_id, command, occurred_at
            )
            if replayed:
                return saved, True

        notify_periods(
            self._on_change,
            [saved.occurred_at, *self._linked_original_moments([saved.id])],
            self._tz,
            self._billing_start_day(),
        )
        return saved, False

    @staticmethod
    def _idempotent_external_id(idempotency_key: str) -> str | None:
        if not idempotency_key:
            return None
        digest = hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()
        return f"{_IDEMPOTENT_PREFIX}{digest}"

    def _find_idempotent_replay(
        self,
        uow: UnitOfWork,
        idempotent_external_id: str,
        command: CreateTransactionCommand,
        occurred_at,
    ) -> Transaction | None:
        existing = uow.transactions.get_by_external_id(Source.MANUAL, idempotent_external_id)
        if existing is None:
            return None
        self._assert_same_idempotent_request(existing, command, occurred_at)
        return existing

    def _build_manual_transaction(
        self,
        uow: UnitOfWork,
        command: CreateTransactionCommand,
        occurred_at,
        idempotent_external_id: str | None,
    ) -> Transaction:
        decision = resolve_category(uow, command.merchant, command.category_id, command.direction)
        now = self._clock.now()
        return Transaction(
            source=Source.MANUAL,
            external_id=idempotent_external_id or f"{_MANUAL_PREFIX}{uuid4().hex}",
            amount_cents=command.amount_cents,
            direction=command.direction,
            occurred_at=occurred_at,
            merchant=command.merchant,
            note=command.note,
            category_id=decision.category_id,
            category_source=decision.source,
            created_at=now,
            updated_at=now,
        )

    def _persist_manual_transaction(
        self,
        uow: UnitOfWork,
        transaction: Transaction,
        idempotent_external_id: str | None,
        command: CreateTransactionCommand,
        occurred_at,
    ) -> tuple[Transaction, bool]:
        try:
            saved = uow.transactions.add(transaction)
            uow.commit()
            return saved, False
        except IntegrityError:
            uow.rollback()
            if idempotent_external_id is None:
                raise
            existing = self._find_idempotent_replay(
                uow, idempotent_external_id, command, occurred_at
            )
            if existing is None:
                raise
            return existing, True

    @staticmethod
    def _assert_same_idempotent_request(
        existing: Transaction,
        command: CreateTransactionCommand,
        occurred_at,
    ) -> None:
        """同一 Idempotency-Key 只允许重放相同请求，内容不一致或已删除时返回 409。"""
        # 软删除记录仍占用唯一 external_id，但不能再作为「创建成功」重放：
        # 否则返回 201 的交易在详情/账本中不可见，形成假成功（N01）。
        if existing.is_deleted:
            raise ConflictError(
                "该幂等键对应的交易已移入回收，不能重放；请更换 Idempotency-Key 后重试"
            )
        same = (
            existing.amount_cents == command.amount_cents
            and existing.direction == command.direction
            and existing.occurred_at == occurred_at
            and (existing.merchant or "").strip() == (command.merchant or "").strip()
            and (existing.note or "") == (command.note or "")
        )
        if not same:
            raise ConflictError("Idempotency-Key 已用于另一笔不同内容的交易")

    def create_screenshot(
        self,
        rows: Sequence[ScreenshotRow],
        skipped_client_ids: Sequence[str] = (),
    ) -> ScreenshotImportResult:
        """截图候选批量入账：source=SCREENSHOT，系统生成 external_id。"""
        skipped_ids = {item for item in skipped_client_ids if item}
        skipped = 0
        moments = []
        created_ids: list[int | None] = []
        failures: list[RowFailure] = []
        created = 0
        with self._uow_factory() as uow:
            row_days: dict[int, object] = {}
            day_ranges: dict[object, tuple] = {}
            for row in rows:
                moment = to_utc(row.occurred_at, self._tz)
                day = local_date(moment, self._tz)
                row_days[id(row)] = day
                if day not in day_ranges:
                    day_ranges[day] = local_day_bounds(day, self._tz)
            existing_by_day: dict[object, list[Transaction]] = defaultdict(list)
            if day_ranges:
                for candidate in uow.transactions.list_in_ranges(list(day_ranges.values())):
                    existing_by_day[local_date(candidate.occurred_at, self._tz)].append(candidate)

            for row in rows:
                if row.client_id and row.client_id in skipped_ids:
                    skipped += 1
                    continue
                if row.amount_cents <= 0:
                    failures.append(RowFailure(row.client_id, "金额必须大于 0"))
                    continue
                try:
                    decision = resolve_category(
                        uow, row.merchant, row.category_id, row.direction
                    )
                except DomainError as exc:  # 单行失败不影响整批
                    failures.append(RowFailure(row.client_id, exc.message))
                    continue
                day = row_days[id(row)]
                is_duplicate = any(
                    candidate.amount_cents == row.amount_cents
                    and _merchants_compatible(row.merchant, candidate.merchant)
                    for candidate in existing_by_day.get(day, ())
                )
                transaction = Transaction(
                    source=Source.SCREENSHOT,
                    external_id=f"{_SCREENSHOT_PREFIX}{uuid4().hex}",
                    amount_cents=row.amount_cents,
                    direction=row.direction,
                    occurred_at=to_utc(row.occurred_at, self._tz),
                    merchant=row.merchant,
                    note=row.note,
                    category_id=decision.category_id,
                    category_source=decision.source,
                    is_duplicate=is_duplicate,
                    created_at=self._clock.now(),
                    updated_at=self._clock.now(),
                )
                saved = uow.transactions.add(transaction)
                existing_by_day[day].append(saved)
                moments.append(saved.occurred_at)
                created_ids.append(saved.id)
                created += 1
            uow.commit()

        if moments:
            moments.extend(self._linked_original_moments(created_ids))
            notify_periods(self._on_change, moments, self._tz, self._billing_start_day())
        return ScreenshotImportResult(
            created=created,
            skipped=skipped,
            failed=len(failures),
            failures=tuple(failures),
        )

    # ------------------------------------------------------------------ 查询

    def list(self, filters: TransactionFilter) -> tuple[list[Transaction], int]:
        with self._uow_factory() as uow:
            return uow.transactions.search(filters)

    def get(self, transaction_id: int, *, include_deleted: bool = False) -> Transaction:
        with self._uow_factory() as uow:
            transaction = uow.transactions.get(transaction_id, include_deleted=include_deleted)
        if transaction is None:
            raise NotFoundError(f"交易 {transaction_id} 不存在")
        return transaction

    def inbox(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        sort: tuple[tuple[str, bool], ...] = (),
    ) -> tuple[list[Transaction], int]:
        """待分类收件箱：转账不参与分类，不进入收件箱。"""
        return self.list(
            TransactionFilter(
                uncategorized=True,
                include_transfers=False,
                sort=sort,
                limit=page_size,
                offset=(page - 1) * page_size,
            )
        )

    # ------------------------------------------------------------------ 修改

    def update(self, transaction_id: int, command: UpdateTransactionCommand) -> Transaction:
        with self._uow_factory() as uow:
            transaction = uow.transactions.get(transaction_id)
            if transaction is None or transaction.is_deleted:
                raise NotFoundError(f"交易 {transaction_id} 不存在")

            self._validate_update_choices(command)
            original_moment = transaction.occurred_at
            old_linked_moments = linked_original_moments(
                uow.transactions.list_all(), [transaction_id]
            )
            self._apply_scalar_updates(uow, transaction, command)
            self._apply_category_update(uow, transaction, command)

            transaction.updated_at = self._clock.now()
            saved = uow.transactions.update(transaction)
            new_linked_moments = linked_original_moments(
                uow.transactions.list_all(), [transaction_id]
            )
            uow.commit()

        notify_periods(
            self._on_change,
            [original_moment, saved.occurred_at, *old_linked_moments, *new_linked_moments],
            self._tz,
            self._billing_start_day(),
        )
        return saved

    @staticmethod
    def _validate_update_choices(command: UpdateTransactionCommand) -> None:
        # 互斥参数：避免 clear_category + recategorize 时静默忽略后者
        choices = [
            command.category_id is not None,
            bool(command.clear_category),
            bool(command.recategorize),
        ]
        if sum(choices) > 1:
            raise ValidationError("categoryId、清空分类、重新分类三者互斥，只能提供一个")

    def _apply_scalar_updates(
        self,
        uow: UnitOfWork,
        transaction: Transaction,
        command: UpdateTransactionCommand,
    ) -> None:
        if command.amount_cents is not None:
            if command.amount_cents <= 0:
                raise ValidationError("金额必须大于 0")
            transaction.amount_cents = command.amount_cents
        if command.direction is not None:
            transaction.direction = Direction(command.direction)
            # 方向改变后原分类可能失效：未显式指定新分类时清空，避免收入挂支出分类
            if command.category_id is None and not command.recategorize:
                self._drop_incompatible_category(uow, transaction)
        if command.merchant is not None:
            normalized = command.merchant.strip()
            if not normalized:
                raise ValidationError("商户名称不能为空")
            transaction.merchant = normalized
        if command.note is not None:
            transaction.note = command.note.strip()
        if command.occurred_at is not None:
            transaction.occurred_at = to_utc(command.occurred_at, self._tz)
        if command.is_duplicate is not None:
            transaction.is_duplicate = command.is_duplicate

    @staticmethod
    def _apply_category_update(
        uow: UnitOfWork,
        transaction: Transaction,
        command: UpdateTransactionCommand,
    ) -> None:
        if command.clear_category:
            transaction.category_id = None
            transaction.category_source = None
        elif command.category_id is not None:
            decision = resolve_category(
                uow,
                transaction.merchant,
                command.category_id,
                transaction.direction,
                # 前端编辑历史记录会原样回传当前分类（FE-02）：已停用也允许保留
                allow_inactive=command.category_id == transaction.category_id,
            )
            transaction.category_id = decision.category_id
            transaction.category_source = decision.source
        elif command.recategorize:
            decision = auto_categorize(uow, transaction.merchant, transaction.direction)
            transaction.category_id = decision.category_id
            transaction.category_source = decision.source

    def soft_delete(self, transaction_id: int, *, hard: bool = False) -> None:
        """财务记录禁止物理删除，只写 deleted_at。"""
        if hard:
            raise HardDeleteForbidden("财务记录禁止物理删除，仅支持移入回收（软删除）")
        with self._uow_factory() as uow:
            transaction = uow.transactions.get(transaction_id)
            if transaction is None or transaction.is_deleted:
                raise NotFoundError(f"交易 {transaction_id} 不存在")
            # 软删除后退款不再进入全量配对，必须在写删除标记前收集原单账期
            linked_moments = linked_original_moments(
                uow.transactions.list_all(), [transaction_id]
            )
            transaction.soft_delete(self._clock.now())
            transaction.updated_at = transaction.deleted_at
            saved = uow.transactions.update(transaction)
            uow.commit()

        notify_periods(
            self._on_change,
            [saved.occurred_at, *linked_moments],
            self._tz,
            self._billing_start_day(),
        )

    def batch_soft_delete(self, transaction_ids: Sequence[int]) -> int:
        """批量软删除（移入回收）；忽略不存在或已删除的 id，返回实际处理条数。"""
        ids = list(dict.fromkeys(transaction_ids))
        if not ids:
            raise ValidationError("ids 不能为空")
        now = self._clock.now()
        moments = []
        deleted = 0
        with self._uow_factory() as uow:
            found = {item.id: item for item in uow.transactions.get_many(ids)}
            linked_moments = linked_original_moments(
                uow.transactions.list_all(),
                [item.id for item in found.values() if not item.is_deleted],
            )
            for transaction_id in ids:
                transaction = found.get(transaction_id)
                if transaction is None or transaction.is_deleted:
                    continue
                transaction.soft_delete(now)
                transaction.updated_at = transaction.deleted_at
                uow.transactions.update(transaction)
                moments.append(transaction.occurred_at)
                deleted += 1
            uow.commit()

        if moments:
            notify_periods(
                self._on_change,
                [*moments, *linked_moments],
                self._tz,
                self._billing_start_day(),
            )
        return deleted

    def restore(self, transaction_id: int) -> Transaction:
        with self._uow_factory() as uow:
            transaction = uow.transactions.get(transaction_id, include_deleted=True)
            if transaction is None:
                raise NotFoundError(f"交易 {transaction_id} 不存在")
            transaction.deleted_at = None
            transaction.updated_at = self._clock.now()
            saved = uow.transactions.update(transaction)
            uow.commit()

        notify_periods(
            self._on_change,
            [saved.occurred_at, *self._linked_original_moments([saved.id])],
            self._tz,
            self._billing_start_day(),
        )
        return saved

    def batch_classify(self, command: BatchClassifyCommand) -> BatchClassifyResult:
        """批量归类；可选同时沉淀一条用户关键词规则（规则冲突时 409）。"""
        ids = tuple(dict.fromkeys(command.transaction_ids))
        if not ids:
            raise ValidationError("ids 不能为空")

        moments: list = []
        failures: list[BatchFailure] = []
        updated = 0
        rule_created = False
        created_rule: CategoryRule | None = None

        with self._uow_factory() as uow:
            category = uow.categories.get(command.category_id)
            if category is None:
                raise NotFoundError(f"分类 {command.category_id} 不存在")
            if not category.is_active:
                raise ValidationError(f"分类「{category.name}」已停用，不能用于新的归类")

            if command.rule_keyword:
                keyword = command.rule_keyword.strip()
                if not keyword:
                    raise ValidationError("规则关键词不能为空")
                if uow.rules.find_duplicate(keyword, category.id or 0, is_builtin=False) is not None:
                    raise DuplicateResourceError(f"规则「{keyword}」已存在")

            found = {item.id: item for item in uow.transactions.get_many(ids)}
            for transaction_id in ids:
                transaction = found.get(transaction_id)
                if transaction is None or transaction.is_deleted:
                    failures.append(BatchFailure(transaction_id, "记录不存在或已移入回收"))
                    continue
                if transaction.direction is Direction.TRANSFER:
                    failures.append(BatchFailure(transaction_id, "转账不参与分类"))
                    continue
                if category.type.value != transaction.direction.value:
                    failures.append(BatchFailure(transaction_id, "分类类型与收支方向不一致"))
                    continue
                transaction.category_id = category.id
                transaction.category_source = CategorySource.USER
                transaction.updated_at = self._clock.now()
                uow.transactions.update(transaction)
                moments.append(transaction.occurred_at)
                updated += 1

            if command.rule_keyword and updated:
                created_rule = uow.rules.add(
                    CategoryRule(
                        keyword=command.rule_keyword.strip(),
                        category_id=category.id or 0,
                        is_builtin=False,
                    )
                )
                rule_created = True

            uow.commit()

        if moments:
            notify_periods(self._on_change, moments, self._tz, self._billing_start_day())
        return BatchClassifyResult(
            updated=updated,
            failed=tuple(failures),
            rule_created=rule_created,
            rule=created_rule,
        )

    def reclassify(self, transaction_ids: Sequence[int] | None = None) -> ReclassifyResult:
        """重跑分类规则（默认只处理待分类收件箱，单次最多 500 条）。"""
        scanned = 0
        updated = 0
        total = 0
        remaining = 0
        invalid_ids: list[int] = []

        with self._uow_factory() as uow:
            if transaction_ids:
                unique_ids = list(dict.fromkeys(transaction_ids))
                total = len(unique_ids)
                found = {item.id: item for item in uow.transactions.get_many(unique_ids)}
                targets = []
                for tid in unique_ids:
                    txn = found.get(tid)
                    if txn is None or txn.is_deleted:
                        invalid_ids.append(tid)
                        continue
                    targets.append(txn)
            else:
                targets, total = uow.transactions.search(
                    TransactionFilter(uncategorized=True, include_transfers=False, limit=500)
                )
                remaining = max(0, total - len(targets))

            for transaction in targets:
                scanned += 1
                if transaction.category_id is not None:
                    continue
                decision = auto_categorize(uow, transaction.merchant, transaction.direction)
                if decision.category_id is not None:
                    transaction.category_id = decision.category_id
                    transaction.category_source = decision.source
                    transaction.updated_at = self._clock.now()
                    uow.transactions.update(transaction)
                    updated += 1
            uow.commit()

        return ReclassifyResult(
            scanned=scanned,
            updated=updated,
            total=total,
            remaining=remaining,
            truncated=remaining > 0,
            invalid_ids=tuple(invalid_ids),
        )

    # -------------------------------------------------------------- 弱指纹查重

    def find_suspected_duplicates(self, probes: Sequence[DuplicateProbe]) -> list[SuspectedDuplicate]:
        """截图导入的弱指纹查重：同日期 + 同金额，商户可对应为 HIGH，缺商户信息为 LOW。

        LOW 仅作为提示返回，不持久化 is_duplicate，避免误把正常交易标记为重复；
        HIGH 命中才写入 is_duplicate 标记，供账本状态与统计 duplicate 使用（可通过 PATCH 撤销）。
        """
        results: list[SuspectedDuplicate] = []
        with self._uow_factory() as uow:
            probe_days = []
            day_ranges: dict[object, tuple] = {}
            for probe in probes:
                moment = to_utc(probe.occurred_at, self._tz)
                day = local_date(moment, self._tz)
                probe_days.append((probe, day))
                if day not in day_ranges:
                    day_ranges[day] = local_day_bounds(day, self._tz)
            candidates = (
                uow.transactions.list_in_ranges(list(day_ranges.values()))
                if day_ranges
                else []
            )
            by_day: dict[object, list[Transaction]] = defaultdict(list)
            for candidate in candidates:
                by_day[local_date(candidate.occurred_at, self._tz)].append(candidate)

            now = self._clock.now()
            changed: dict[int, Transaction] = {}
            for probe, day in probe_days:
                probe_merchant = normalize_text(probe.merchant)
                for candidate in by_day.get(day, ()):
                    if candidate.amount_cents != probe.amount_cents:
                        continue
                    if local_date(candidate.occurred_at, self._tz) != day:
                        continue
                    candidate_merchant = normalize_text(candidate.merchant)
                    if probe_merchant and candidate_merchant:
                        if (
                            probe_merchant != candidate_merchant
                            and probe_merchant not in candidate_merchant
                            and candidate_merchant not in probe_merchant
                        ):
                            continue
                        confidence = "HIGH"
                    else:
                        confidence = "LOW"
                    if candidate.id is None:
                        continue
                    results.append(
                        SuspectedDuplicate(
                            transaction_id=candidate.id,
                            merchant=candidate.merchant,
                            amount_cents=candidate.amount_cents,
                            occurred_at=candidate.occurred_at,
                            external_id=candidate.external_id,
                            confidence=confidence,
                        )
                    )
                    if confidence == "HIGH" and not candidate.is_duplicate:
                        candidate.is_duplicate = True
                        candidate.updated_at = now
                        changed[candidate.id] = candidate
            for transaction in changed.values():
                uow.transactions.update(transaction)
            if changed:
                uow.commit()
        return results

    # ------------------------------------------------------------------ 内部

    @staticmethod
    def _drop_incompatible_category(uow: UnitOfWork, transaction: Transaction) -> None:
        """方向变化后清空不兼容分类（转账一律不挂分类），保证统计口径一致。"""
        if transaction.category_id is None:
            return
        if transaction.direction is Direction.TRANSFER:
            transaction.category_id = None
            transaction.category_source = None
            return
        category = uow.categories.get(transaction.category_id)
        if category is not None and category.type.value != transaction.direction.value:
            transaction.category_id = None
            transaction.category_source = None


def _merchants_compatible(left: str, right: str) -> bool:
    """弱指纹商户匹配：任一缺失视为可匹配，否则要求相等或包含。"""
    a, b = normalize_text(left), normalize_text(right)
    if not a or not b:
        return True
    return a == b or a in b or b in a
