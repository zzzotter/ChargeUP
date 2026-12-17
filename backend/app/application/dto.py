"""用例输入/输出对象（与 HTTP DTO 解耦）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from app.domain.entities import (
    Category,
    CategoryRule,
    ImportFailure,
    PurchaseIntent,
    WardrobeItem,
)
from app.domain.enums import CategorySource, Direction, Persona, Source

# ------------------------------------------------------------------ 交易


@dataclass(frozen=True)
class CreateTransactionCommand:
    """POST /transactions：服务端固定 source=MANUAL 并生成 external_id。"""

    amount_cents: int
    occurred_at: datetime
    direction: Direction = Direction.EXPENSE
    merchant: str = ""
    note: str = ""
    category_id: int | None = None
    idempotency_key: str | None = None


@dataclass(frozen=True)
class UpdateTransactionCommand:
    merchant: str | None = None
    amount_cents: int | None = None
    direction: Direction | None = None
    occurred_at: datetime | None = None
    note: str | None = None
    category_id: int | None = None
    clear_category: bool = False
    recategorize: bool = False
    is_duplicate: bool | None = None
    # 人工关联/取消退款原单（显式传 refundOfTransactionId 为 null 等价于取消）
    refund_of_transaction_id: int | None = None
    clear_refund_link: bool = False


@dataclass(frozen=True)
class RefundCandidate:
    """一笔未关联收入可对应的支出原单候选（人工确认用，不直接改变统计）。"""

    original_id: int
    merchant: str
    amount_cents: int
    occurred_at: datetime
    remaining_cents: int
    # EXACT：商户名精确相等；BRAND：品牌简称 ⊂ 公司全称（低可信度）
    relation: str
    delta_days: int


@dataclass(frozen=True)
class ScreenshotRow:
    """截图 OCR 校对后的单行候选（client_id 仅用于回传跳过/失败）。"""

    amount_cents: int
    occurred_at: datetime
    merchant: str = ""
    direction: Direction = Direction.EXPENSE
    note: str = ""
    category_id: int | None = None
    client_id: str | None = None


@dataclass(frozen=True)
class RowFailure:
    client_id: str | None
    reason: str


@dataclass(frozen=True)
class ScreenshotImportResult:
    created: int
    skipped: int
    failed: int
    failures: tuple[RowFailure, ...] = ()


@dataclass(frozen=True)
class BatchClassifyCommand:
    transaction_ids: tuple[int, ...]
    category_id: int
    rule_keyword: str | None = None


@dataclass(frozen=True)
class BatchFailure:
    transaction_id: int
    reason: str


@dataclass(frozen=True)
class BatchClassifyResult:
    updated: int
    failed: tuple[BatchFailure, ...] = ()
    rule_created: bool = False
    # 前端 BatchClassifyResult 要求直接返回沉淀后的规则对象
    rule: CategoryRule | None = None


@dataclass(frozen=True)
class DuplicateProbe:
    merchant: str
    amount_cents: int
    occurred_at: datetime


@dataclass(frozen=True)
class SuspectedDuplicate:
    transaction_id: int
    merchant: str
    amount_cents: int
    occurred_at: datetime
    external_id: str
    confidence: str = "HIGH"  # HIGH=商户可对应；LOW=商户缺失，仅同日同额


@dataclass(frozen=True)
class ReclassifyResult:
    scanned: int
    updated: int
    total: int = 0
    remaining: int = 0
    truncated: bool = False
    invalid_ids: tuple[int, ...] = ()


# ------------------------------------------------------------------ 导入


@dataclass(frozen=True)
class ImportReportData:
    import_id: int
    filename: str
    source: Source
    encoding: str
    recognized: int
    skipped_header_rows: int
    duplicated: int
    failed: int
    created: int
    duration_ms: int
    failures: tuple[ImportFailure, ...] = field(default_factory=tuple)


# ------------------------------------------------------------------ 统计


@dataclass(frozen=True)
class StatsSummaryData:
    month: str
    total_expense_cents: int
    total_income_cents: int
    # 消费口径的实际花费：支出扣除归集到原单的全部实际退款（含跨账期退款）
    actual_expense_cents: int = 0
    # 总额法：计入总收入那部分退款的笔数（旧口径是「被剔除的退款笔数」）
    refund_income_count: int = 0
    excluded_transfer_count: int = 0
    uncategorized_count: int = 0
    # 前端 MonthSummary.duplicate：疑似重复交易笔数
    duplicate_count: int = 0
    # 净结余 = 总支出 − 总收入（现金流口径，接口字段名保持不变）
    net_balance_cents: int = 0
    # 实际账期区间（含起止本地日期，O2）
    period_start: date | None = None
    period_end: date | None = None
    # 退款超过原单、未计入消费抵扣的金额与原单数量（G3）
    refund_excess_cents: int = 0
    refund_excess_count: int = 0
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class MonthlyTrendPoint:
    month: str
    expense_cents: int


@dataclass(frozen=True)
class CategoryStat:
    category_id: int | None
    name: str
    amount_cents: int
    ratio: float


# ------------------------------------------------------------------ 分类


@dataclass(frozen=True)
class CategoryView:
    category: Category
    rule_count: int
    transaction_count: int = 0


@dataclass(frozen=True)
class CategorySuggestion:
    category_id: int | None
    matched_by: CategorySource | None
    rule_keyword: str | None


@dataclass(frozen=True)
class RuleTestResult:
    matched: bool
    category_id: int | None = None
    category_name: str | None = None
    rule_id: int | None = None
    rule_keyword: str | None = None
    rule_source: CategorySource | None = None


# ------------------------------------------------------------------ P1 物品档案


@dataclass(frozen=True)
class CreateWardrobeItemCommand:
    name: str
    price_cents: int
    purchased_at: datetime
    first_worn_at: datetime | None = None
    category_id: int | None = None
    image_hash: str | None = None
    image_url: str | None = None


@dataclass(frozen=True)
class UpdateWardrobeItemCommand:
    name: str | None = None
    price_cents: int | None = None
    purchased_at: datetime | None = None
    first_worn_at: datetime | None = None
    clear_first_worn: bool = False
    category_id: int | None = None
    clear_category: bool = False
    image_hash: str | None = None
    image_url: str | None = None


@dataclass(frozen=True)
class WardrobeTimelineEvent:
    at: datetime
    label: str


@dataclass(frozen=True)
class WardrobeItemView:
    item: WardrobeItem
    days_since: int
    daily_cost_cents: int
    timeline: tuple[WardrobeTimelineEvent, ...] = ()


@dataclass(frozen=True)
class ImageUploadResult:
    image_url: str
    image_hash: str


# ------------------------------------------------------------------ P2 购买意图


@dataclass(frozen=True)
class CreatePurchaseIntentCommand:
    item_name: str
    price_cents: int
    image_url: str | None = None
    link: str | None = None
    reason: str | None = None


@dataclass(frozen=True)
class SimilarItemView:
    item_id: int
    name: str
    similarity: float
    daily_cost_cents: int
    purchased_at: datetime
    category_id: int | None = None


@dataclass(frozen=True)
class PersuasionResult:
    text: str
    persona: Persona
    degraded: bool
    work_hours: float | None = None


@dataclass(frozen=True)
class PurchaseIntentView:
    intent: PurchaseIntent
    remaining_seconds: int
    expired: bool
