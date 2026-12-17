"""HTTP DTO（Pydantic v2）：对齐前端《页面清单》§7 契约。

约定：
- 字段一律 lowerCamelCase（alias_generator=to_camel），请求/响应同构；
- 金额一律整数「分」，字段名为 amount / totalExpense 等；
- id 对外序列化为字符串，入参路径仍用整数（Pydantic 宽松接受 "12"）；
- 时间 ISO 8601 带 +08:00 偏移。
"""

from __future__ import annotations

from datetime import date, datetime, tzinfo
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic.alias_generators import to_camel

from app.application.dto import (
    BatchClassifyResult,
    CategorySuggestion,
    CategoryView,
    ImportReportData,
    PersuasionResult,
    PurchaseIntentView,
    RefundCandidate,
    RuleTestResult,
    SimilarItemView,
    StatsSummaryData,
    WardrobeItemView,
)
from app.domain.entities import (
    Budget,
    BudgetEvent,
    CategoryRule,
    ImportRecord,
    Transaction,
    validate_http_link,
)
from app.domain.enums import (
    AlertLevel,
    CategorySource,
    CategoryType,
    Direction,
    ImportRowStatus,
    Persona,
    Source,
)
from app.domain.errors import ValidationError as DomainValidationError
from app.domain.money import MAX_AMOUNT_CENTS
from app.domain.time import validate_transaction_time


class ApiModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
    )


# --------------------------------------------------------------------- 校验工具

def _validate_occurred_at(value: datetime) -> datetime:
    """记账时间必须带时区，且限制在 2000 年至今后一年内（复用领域层校验）。"""
    return validate_transaction_time(value)


def _validate_image_url(value: str | None) -> str | None:
    """图片地址仅允许站内 /uploads/ 相对路径或 https:// 地址。"""
    if value is None:
        return None
    candidate = value.strip()
    if not candidate:
        return None
    if candidate.startswith("/uploads/"):
        if (
            ".." in candidate
            or "\\" in candidate
            or any(ord(char) < 32 or ord(char) == 127 for char in candidate)
        ):
            raise ValueError("图片地址路径不合法")
        return candidate
    if candidate.startswith("https://"):
        parsed = urlsplit(candidate)
        if parsed.scheme == "https" and parsed.hostname:
            return candidate
    raise ValueError("图片地址仅支持站内 /uploads/ 相对路径或 https:// 链接")


# --------------------------------------------------------------------- 通用


class ErrorBody(ApiModel):
    code: str
    message: str
    details: dict = Field(default_factory=dict)


class Page[T](ApiModel):
    items: list[T]
    page: int
    page_size: int
    total: int


# --------------------------------------------------------------------- 交易


TransactionInputDirection = Literal["EXPENSE", "INCOME"]


class TransactionInput(ApiModel):
    merchant: str = Field(min_length=1, max_length=255)
    amount: int = Field(
        strict=True, gt=0, le=MAX_AMOUNT_CENTS, description="金额（整数分，仅接受 JSON integer）"
    )
    direction: TransactionInputDirection
    occurred_at: datetime
    category_id: int | None = None
    note: str | None = Field(default=None, max_length=1000)

    @field_validator("merchant")
    @classmethod
    def _merchant_not_blank(cls, value: str) -> str:
        # 纯空白在 min_length 校验下仍会通过，必须在归一化后再判定一次
        normalized = value.strip()
        if not normalized:
            raise ValueError("商户名称不能为空")
        return normalized

    @field_validator("occurred_at")
    @classmethod
    def _occurred_at_in_range(cls, value: datetime) -> datetime:
        return _validate_occurred_at(value)


class TransactionUpdateRequest(ApiModel):
    merchant: str | None = Field(default=None, max_length=255)
    amount: int | None = Field(default=None, strict=True, gt=0, le=MAX_AMOUNT_CENTS)
    direction: Direction | None = None
    occurred_at: datetime | None = None
    note: str | None = Field(default=None, max_length=1000)
    category_id: int | None = Field(
        default=None, description="显式传 null 等价于清空分类"
    )
    clear_category: bool = False
    recategorize: bool = False
    is_duplicate: bool | None = Field(
        default=None, description="显式传 true/false 可标记或取消疑似重复"
    )
    refund_of_transaction_id: int | None = Field(
        default=None, description="人工关联退款原单（支出交易 id）；显式传 null 等价于取消关联"
    )
    clear_refund_link: bool = False

    @field_validator("merchant")
    @classmethod
    def _merchant_not_blank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("商户名称不能为空")
        return normalized

    @field_validator("occurred_at")
    @classmethod
    def _occurred_at_in_range(cls, value: datetime | None) -> datetime | None:
        return _validate_occurred_at(value) if value is not None else None

    @property
    def clears_category(self) -> bool:
        explicit_null = "category_id" in self.model_fields_set and self.category_id is None
        return bool(self.clear_category) or explicit_null

    @property
    def clears_refund_link(self) -> bool:
        explicit_null = (
            "refund_of_transaction_id" in self.model_fields_set
            and self.refund_of_transaction_id is None
        )
        return bool(self.clear_refund_link) or explicit_null

    @model_validator(mode="after")
    def _check_exclusive(self) -> TransactionUpdateRequest:
        chosen = sum([self.category_id is not None, self.clears_category, bool(self.recategorize)])
        if chosen > 1:
            raise ValueError("categoryId、清空分类、重新分类三者互斥，只能提供一个")
        if self.refund_of_transaction_id is not None and self.clear_refund_link:
            raise ValueError("refundOfTransactionId 与 clearRefundLink 互斥，只能提供一个")
        return self


class RefundLinkRequest(ApiModel):
    """人工把当前收入关联为指定支出原单的退款。"""

    original_id: int = Field(strict=True, gt=0)


class RefundCandidateRead(ApiModel):
    """可人工关联的支出原单候选。"""

    original_id: str
    merchant: str
    amount: int
    occurred_at: datetime
    remaining: int
    # EXACT 商户精确相等；BRAND 品牌简称⊂公司全称（低可信度）
    relation: str
    delta_days: int


def refund_candidate_to_read(candidate: RefundCandidate, tz: tzinfo) -> RefundCandidateRead:
    return RefundCandidateRead(
        original_id=str(candidate.original_id),
        merchant=candidate.merchant,
        amount=candidate.amount_cents,
        occurred_at=candidate.occurred_at.astimezone(tz),
        remaining=candidate.remaining_cents,
        relation=candidate.relation,
        delta_days=candidate.delta_days,
    )


class TransactionRead(ApiModel):
    id: str
    source: Source
    external_id: str
    merchant: str
    amount: int = Field(description="金额（整数分）")
    direction: Direction
    category_id: str | None
    occurred_at: datetime
    note: str | None
    refund_of_transaction_id: str | None
    category_source: CategorySource | None
    deleted_at: datetime | None
    # 前端 Transaction.status：classified / uncategorized / refund / duplicate
    status: Literal["classified", "uncategorized", "refund", "duplicate"]
    updated_at: datetime | None
    # 编辑/详情时可附带的业务提示（如退款超过原单，G3/O4）
    warnings: list[str] = Field(default_factory=list)


class BatchRuleInput(ApiModel):
    keyword: str = Field(min_length=1, max_length=64)


class BatchClassifyRequest(ApiModel):
    ids: list[int] = Field(min_length=1, max_length=500)
    category_id: int
    create_rule: BatchRuleInput | None = None


class BatchSoftDeleteRequest(ApiModel):
    """§5.1：批量软删除的请求体，一次最多 500 条。"""

    ids: list[int] = Field(min_length=1, max_length=500)


class BatchSoftDeleteRead(ApiModel):
    """§5.1：实际写入 deletedAt 的条数；不存在或已删除的 id 不计入。"""

    deleted: int


class BatchFailureRead(ApiModel):
    id: str
    reason: str


class BatchClassifyRead(ApiModel):
    updated: int
    failed: list[BatchFailureRead]
    rule_created: bool
    # 前端 BatchClassifyResult.rule：本次沉淀的规则（未建规则为 null）
    rule: RuleRead | None = None


class ScreenshotRowInput(ApiModel):
    client_id: str | None = None
    merchant: str = Field(default="", max_length=255)
    amount: int = Field(strict=True, gt=0, le=MAX_AMOUNT_CENTS)
    direction: TransactionInputDirection = "EXPENSE"
    occurred_at: datetime
    category_id: int | None = None
    note: str | None = Field(default=None, max_length=1000)

    @field_validator("occurred_at")
    @classmethod
    def _occurred_at_in_range(cls, value: datetime) -> datetime:
        return _validate_occurred_at(value)


class ScreenshotCandidatesRequest(ApiModel):
    rows: list[ScreenshotRowInput] = Field(default_factory=list, max_length=200)
    skipped_client_ids: list[str] = Field(default_factory=list, max_length=200)


class ScreenshotFailureRead(ApiModel):
    client_id: str | None
    reason: str


class ScreenshotCandidatesRead(ApiModel):
    created: int
    skipped: int
    failed: int
    failures: list[ScreenshotFailureRead]


class DuplicateProbeRequest(ApiModel):
    merchant: str = Field(default="", max_length=255)
    amount: int = Field(strict=True, gt=0, le=MAX_AMOUNT_CENTS)
    occurred_at: datetime

    @field_validator("occurred_at")
    @classmethod
    def _occurred_at_in_range(cls, value: datetime) -> datetime:
        return _validate_occurred_at(value)


class DuplicateProbeList(ApiModel):
    items: list[DuplicateProbeRequest] = Field(min_length=1, max_length=200)


class SuspectedDuplicateRead(ApiModel):
    transaction_id: str
    merchant: str
    amount: int
    occurred_at: datetime
    external_id: str
    confidence: str


class SuspectedDuplicateList(ApiModel):
    items: list[SuspectedDuplicateRead]


class ReclassifyRequest(ApiModel):
    transaction_ids: list[int] | None = Field(default=None, max_length=500)


class ReclassifyResultRead(ApiModel):
    scanned: int
    updated: int
    total: int
    remaining: int
    truncated: bool
    invalid_ids: list[str]


# --------------------------------------------------------------------- 分类


class CategoryCreateRequest(ApiModel):
    name: str = Field(min_length=1, max_length=64)
    type: CategoryType
    color: str | None = Field(default=None, max_length=16)


class CategoryUpdateRequest(ApiModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    color: str | None = Field(default=None, max_length=16)
    is_active: bool | None = None

    @property
    def update_color(self) -> bool:
        return "color" in self.model_fields_set


class CategoryRead(ApiModel):
    id: str
    name: str
    type: CategoryType
    color: str | None
    is_active: bool
    source: str = Field(description="BUILTIN=内置分类，USER=自定义分类")
    rule_count: int
    # 前端 CategoryWithCount 字段
    tone: Literal["coral", "mint", "lilac", "clay", "default"]
    is_builtin: bool
    transaction_count: int


class RuleCreateRequest(ApiModel):
    keyword: str = Field(min_length=1, max_length=64)
    category_id: int
    priority: int = 0


class RuleRead(ApiModel):
    id: str
    keyword: str
    category_id: str
    is_builtin: bool
    priority: int
    # 前端 CategoryRule.source：USER / BUILTIN
    source: Literal["USER", "BUILTIN"]
    # 启用状态（默认 true）；停用后不再参与自动归类，可随时恢复
    is_active: bool = True


class RuleUpdateRequest(ApiModel):
    """规则启停：仅翻转启用状态，内置规则的删除保护不变。"""

    is_active: bool


class CategorySuggestRead(ApiModel):
    category_id: str | None
    matched_by: CategorySource | None
    keyword: str | None
    # 兼容既有调用方：与 keyword 同值
    rule_keyword: str | None


class RuleTestRequest(ApiModel):
    name: str = Field(min_length=1, max_length=255)


class RuleTestRead(ApiModel):
    matched: bool
    category_id: str | None = None
    category_name: str | None = None
    rule_id: str | None = None
    rule_keyword: str | None = None
    rule_source: CategorySource | None = None
    # 前端 RuleTestResult 字段
    matched_by: Literal["RULE", "BUILTIN"] | None = None
    keyword: str | None = None
    source: Literal["USER", "BUILTIN"] | None = None


# --------------------------------------------------------------------- 导入


class ImportFailureRead(ApiModel):
    row_number: int
    reason: str
    raw: str | None = None


class ImportReportRead(ApiModel):
    import_id: str
    recognized: int
    skipped_header_rows: int
    duplicated: int
    failed: int
    created: int
    failures: list[ImportFailureRead]
    duration_ms: int


class ImportRecordRead(ApiModel):
    id: str
    filename: str
    source: Source
    recognized: int
    skipped_header_rows: int
    duplicated: int
    failed: int
    created: int
    duration_ms: int
    created_at: datetime


class ImportIssueRead(ApiModel):
    line_no: int
    status: ImportRowStatus
    detail: str
    raw: str


# --------------------------------------------------------------------- 统计


class StatsSummaryRead(ApiModel):
    month: str
    total_expense: int
    total_income: int
    # 消费口径实际花费（预算/预警基数）：支出减去归集到原单的全部实际退款
    actual_expense: int
    # 总额法（BE-07）：计入总收入那部分退款的笔数，不再有「被剔除的退款」
    refund_income_count: int
    # 过渡别名：与 refund_income_count 同值，待前端切换完成后移除
    excluded_refund_count: int
    excluded_transfer_count: int
    uncategorized_count: int
    # 净结余 = 总支出 − 总收入（现金流口径，字段名保持不变）
    net_balance: int
    # 前端 MonthSummary 字段
    uncategorized: int
    duplicate: int
    # 实际账期起止日期（按当前账单起始日，O2）
    period_start: date | None = None
    period_end: date | None = None
    # 退款超过原单、未计入消费抵扣的金额与原单数量（G3）
    refund_excess_amount: int = 0
    refund_excess_count: int = 0
    warnings: list[str] = Field(default_factory=list)


class MonthlyTrendPointRead(ApiModel):
    month: str
    expense: int


class CategoryStatRead(ApiModel):
    category_id: str | None
    name: str
    amount: int
    ratio: float


# --------------------------------------------------------------------- 预算


class BudgetUpsertRequest(ApiModel):
    month: str | None = Field(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    amount: int = Field(
        strict=True, gt=0, le=MAX_AMOUNT_CENTS, description="月度预算（整数分）"
    )
    warn_threshold: float | None = Field(default=None, gt=0, le=1)
    alert_threshold: float | None = Field(default=None, gt=0, le=1)


class BudgetRead(ApiModel):
    month: str
    amount: int | None
    warn_threshold: float
    alert_threshold: float
    configured: bool


class AlertEventRead(ApiModel):
    id: str
    level: AlertLevel
    period: str
    threshold: float
    actual: int
    created_at: datetime
    read: bool
    # 前端 AlertEvent.budget：触发时的预算（分），取事件快照而非当前预算
    budget: int
    # 撤销时间；为空表示当前仍生效，非空表示历史事件（M-01）
    revoked_at: datetime | None = None


class AlertPatchRequest(ApiModel):
    read: bool = True


# --------------------------------------------------------------------- 设置


class ModulesRead(ApiModel):
    wardrobe: bool
    intents: bool
    feedback: bool


class ModulesUpdate(ApiModel):
    wardrobe: bool | None = None
    intents: bool | None = None
    feedback: bool | None = None


class SettingsRead(ApiModel):
    hourly_rate: int | None
    persona: Persona
    modules: ModulesRead
    # 账单起始日（BE-06）：1–28，1 等价自然月
    billing_cycle_start_day: int


class SettingsUpdateRead(SettingsRead):
    """PATCH /settings 响应：修改账期起始日时附带历史数据影响提示。"""

    billing_cycle_notice: str | None = None


class SettingsUpdateRequest(ApiModel):
    hourly_rate: int | None = Field(default=None, strict=True, ge=0, le=MAX_AMOUNT_CENTS)
    persona: Persona | None = None
    modules: ModulesUpdate | None = None
    billing_cycle_start_day: int | None = Field(default=None, strict=True, ge=1, le=28)

    @property
    def sets_hourly_rate(self) -> bool:
        return "hourly_rate" in self.model_fields_set or "hourlyRate" in self.model_fields_set

    @property
    def sets_billing_cycle_start_day(self) -> bool:
        return (
            "billing_cycle_start_day" in self.model_fields_set
            or "billingCycleStartDay" in self.model_fields_set
        )


# --------------------------------------------------------------------- P1 物品档案


class WardrobeItemCreateRequest(ApiModel):
    name: str = Field(min_length=1, max_length=255)
    price: int = Field(strict=True, ge=0, le=MAX_AMOUNT_CENTS, description="购入价格（整数分）")
    purchased_at: datetime
    category_id: int | None = None
    first_worn_at: datetime | None = None
    image_hash: str | None = Field(default=None, max_length=128)
    image_url: str | None = Field(default=None, max_length=1024)

    @field_validator("image_url")
    @classmethod
    def _check_image_url(cls, value: str | None) -> str | None:
        return _validate_image_url(value)

    @field_validator("purchased_at")
    @classmethod
    def _purchased_at_in_range(cls, value: datetime) -> datetime:
        return _validate_occurred_at(value)

    @field_validator("first_worn_at")
    @classmethod
    def _first_worn_at_in_range(cls, value: datetime | None) -> datetime | None:
        return _validate_occurred_at(value) if value is not None else None


class WardrobeItemUpdateRequest(ApiModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    price: int | None = Field(default=None, strict=True, ge=0, le=MAX_AMOUNT_CENTS)
    purchased_at: datetime | None = None
    category_id: int | None = None
    clear_category: bool = False
    first_worn_at: datetime | None = None
    clear_first_worn: bool = False
    image_hash: str | None = Field(default=None, max_length=128)
    image_url: str | None = Field(default=None, max_length=1024)

    @field_validator("image_url")
    @classmethod
    def _check_image_url(cls, value: str | None) -> str | None:
        return _validate_image_url(value)

    @field_validator("purchased_at")
    @classmethod
    def _purchased_at_in_range(cls, value: datetime | None) -> datetime | None:
        return _validate_occurred_at(value) if value is not None else None

    @field_validator("first_worn_at")
    @classmethod
    def _first_worn_at_in_range(cls, value: datetime | None) -> datetime | None:
        return _validate_occurred_at(value) if value is not None else None

    @property
    def clears_category(self) -> bool:
        return bool(self.clear_category) or (
            "category_id" in self.model_fields_set and self.category_id is None
        )

    @property
    def clears_first_worn(self) -> bool:
        return bool(self.clear_first_worn) or (
            "first_worn_at" in self.model_fields_set and self.first_worn_at is None
        )

    @model_validator(mode="after")
    def _check_exclusive(self) -> WardrobeItemUpdateRequest:
        # 同一次 PATCH 中「设置」与「清空」互斥，避免用户传入的值被静默丢弃
        if self.first_worn_at is not None and self.clear_first_worn:
            raise ValueError("firstWornAt 与 clearFirstWorn 互斥，只能提供一个")
        if self.category_id is not None and self.clear_category:
            raise ValueError("categoryId 与 clearCategory 互斥，只能提供一个")
        return self


class WardrobeTimelineRead(ApiModel):
    at: datetime
    label: str


class WardrobeImageUploadRead(ApiModel):
    """§5.2：图片上传结果，地址可直接用于 <img src>。"""

    image_url: str
    image_hash: str


WardrobeImageRead = WardrobeImageUploadRead


class WardrobeItemRead(ApiModel):
    id: str
    name: str
    price: int
    purchased_at: datetime
    first_worn_at: datetime | None
    image_hash: str | None
    image_url: str | None
    category_id: str | None
    daily_cost: int = Field(description="日均成本（整数分，四舍五入）")
    days_since: int = Field(description="已穿天数，未填写首次穿着日期时为 1")
    worn_timeline: list[WardrobeTimelineRead]
    deleted_at: datetime | None


# --------------------------------------------------------------------- P2 购买意图


class PurchaseIntentCreateRequest(ApiModel):
    item_name: str = Field(min_length=1, max_length=255)
    price: int = Field(strict=True, gt=0, le=MAX_AMOUNT_CENTS, description="价格（整数分）")
    image_url: str | None = Field(default=None, max_length=1024)
    link: str | None = Field(default=None, max_length=1024)
    reason: str | None = Field(default=None, max_length=2000)

    @field_validator("image_url")
    @classmethod
    def _check_image_url(cls, value: str | None) -> str | None:
        return _validate_image_url(value)

    @field_validator("link")
    @classmethod
    def _check_link(cls, value: str | None) -> str | None:
        try:
            return validate_http_link(value)
        except DomainValidationError as exc:
            raise ValueError(exc.message) from exc


class PurchaseIntentRead(ApiModel):
    id: str
    item_name: str
    price: int
    image_url: str | None
    link: str | None
    reason: str | None
    status: str
    cooling_ends_at: datetime | None
    decision: str | None
    deferred_once: bool
    created_at: datetime | None
    # 倒计时辅助字段，便于列表页直接展示
    remaining_seconds: int
    expired: bool


class DecisionRequest(ApiModel):
    decision: Literal["BOUGHT", "ABANDONED", "DEFERRED"]


class PersuasionRequest(ApiModel):
    persona: Persona | None = None


class PersuasionRead(ApiModel):
    text: str
    persona: Persona
    degraded: bool
    work_hours: float | None


class SimilarItemRead(ApiModel):
    item_id: str
    name: str
    similarity: float
    daily_cost: int
    purchased_at: datetime
    category_id: str | None


# --------------------------------------------------------------------- 映射

_TONE_CYCLE = ("coral", "mint", "lilac", "clay")
# 内置分类固定配色，避免重启或改库后颜色漂移
_TONE_BY_NAME = {
    "餐饮": "coral",
    "交通": "mint",
    "购物": "lilac",
    "居住": "clay",
    "娱乐": "default",
    "医疗": "default",
    "其他支出": "default",
    "工资": "mint",
    "退款": "mint",
    "其他收入": "default",
}


def category_tone(category) -> str:
    """把 color 或分类名映射到前端设计令牌（coral/mint/lilac/clay/default）。"""
    if category.color in _TONE_CYCLE or category.color == "default":
        return category.color
    if category.name in _TONE_BY_NAME:
        return _TONE_BY_NAME[category.name]
    return _TONE_CYCLE[(category.id or 0) % len(_TONE_CYCLE)]


def transaction_status(transaction: Transaction) -> str:
    """派生前端展示状态：退款 > 疑似重复 > 未分类 > 已分类。"""
    if transaction.refund_of_transaction_id is not None:
        return "refund"
    if transaction.is_duplicate:
        return "duplicate"
    if transaction.category_id is None:
        return "uncategorized"
    return "classified"


def transaction_to_read(
    transaction: Transaction, tz: tzinfo, *, warnings: list[str] | None = None
) -> TransactionRead:
    return TransactionRead(
        id=str(transaction.id or 0),
        source=transaction.source,
        external_id=transaction.external_id,
        merchant=transaction.merchant,
        amount=transaction.amount_cents,
        direction=transaction.direction,
        category_id=str(transaction.category_id) if transaction.category_id is not None else None,
        occurred_at=transaction.occurred_at.astimezone(tz),
        note=transaction.note or None,
        refund_of_transaction_id=(
            str(transaction.refund_of_transaction_id)
            if transaction.refund_of_transaction_id is not None
            else None
        ),
        category_source=transaction.category_source,
        deleted_at=transaction.deleted_at.astimezone(tz) if transaction.deleted_at else None,
        status=transaction_status(transaction),
        updated_at=transaction.updated_at.astimezone(tz) if transaction.updated_at else None,
        warnings=list(warnings or ()),
    )


def category_to_read(view: CategoryView) -> CategoryRead:
    category = view.category
    return CategoryRead(
        id=str(category.id or 0),
        name=category.name,
        type=category.type,
        color=category.color,
        is_active=category.is_active,
        source="BUILTIN" if category.is_builtin else "USER",
        rule_count=view.rule_count,
        tone=category_tone(category),
        is_builtin=category.is_builtin,
        transaction_count=view.transaction_count,
    )


def rule_to_read(rule: CategoryRule) -> RuleRead:
    return RuleRead(
        id=str(rule.id or 0),
        keyword=rule.keyword,
        category_id=str(rule.category_id),
        is_builtin=rule.is_builtin,
        priority=rule.priority,
        source="BUILTIN" if rule.is_builtin else "USER",
        is_active=rule.is_active,
    )


def suggestion_to_read(item: CategorySuggestion) -> CategorySuggestRead:
    return CategorySuggestRead(
        category_id=str(item.category_id) if item.category_id is not None else None,
        matched_by=item.matched_by,
        keyword=item.rule_keyword,
        rule_keyword=item.rule_keyword,
    )


def rule_test_to_read(result: RuleTestResult) -> RuleTestRead:
    is_builtin = result.rule_source is CategorySource.BUILTIN
    has_rule = result.rule_source is not None
    return RuleTestRead(
        matched=result.matched,
        category_id=str(result.category_id) if result.category_id is not None else None,
        category_name=result.category_name,
        rule_id=str(result.rule_id) if result.rule_id is not None else None,
        rule_keyword=result.rule_keyword,
        rule_source=result.rule_source,
        matched_by=("BUILTIN" if is_builtin else "RULE") if has_rule else None,
        keyword=result.rule_keyword,
        source=("BUILTIN" if is_builtin else "USER") if has_rule else None,
    )


def batch_result_to_read(result: BatchClassifyResult) -> BatchClassifyRead:
    return BatchClassifyRead(
        updated=result.updated,
        failed=[
            BatchFailureRead(id=str(item.transaction_id), reason=item.reason)
            for item in result.failed
        ],
        rule_created=result.rule_created,
        rule=rule_to_read(result.rule) if result.rule is not None else None,
    )


def import_report_to_read(report: ImportReportData) -> ImportReportRead:
    return ImportReportRead(
        import_id=str(report.import_id),
        recognized=report.recognized,
        skipped_header_rows=report.skipped_header_rows,
        duplicated=report.duplicated,
        failed=report.failed,
        created=report.created,
        failures=[
            ImportFailureRead(row_number=item.row_number, reason=item.reason, raw=item.raw)
            for item in report.failures
        ],
        duration_ms=report.duration_ms,
    )


def import_record_to_read(record: ImportRecord, tz: tzinfo) -> ImportRecordRead:
    return ImportRecordRead(
        id=str(record.id or 0),
        filename=record.filename,
        source=record.source,
        recognized=record.recognized,
        skipped_header_rows=record.skipped_header_rows,
        duplicated=record.duplicated,
        failed=record.failed,
        created=record.created,
        duration_ms=record.duration_ms,
        created_at=(record.created_at or datetime.now(tz)).astimezone(tz),
    )


def stats_summary_to_read(data: StatsSummaryData) -> StatsSummaryRead:
    return StatsSummaryRead(
        month=data.month,
        total_expense=data.total_expense_cents,
        total_income=data.total_income_cents,
        actual_expense=data.actual_expense_cents,
        refund_income_count=data.refund_income_count,
        excluded_refund_count=data.refund_income_count,
        excluded_transfer_count=data.excluded_transfer_count,
        uncategorized_count=data.uncategorized_count,
        net_balance=data.net_balance_cents,
        uncategorized=data.uncategorized_count,
        duplicate=data.duplicate_count,
        period_start=data.period_start,
        period_end=data.period_end,
        refund_excess_amount=data.refund_excess_cents,
        refund_excess_count=data.refund_excess_count,
        warnings=list(data.warnings),
    )


def budget_to_read(budget: Budget) -> BudgetRead:
    return BudgetRead(
        month=budget.period,
        amount=budget.amount_cents,
        warn_threshold=round(budget.warn_bps / 10000, 4),
        alert_threshold=round(budget.alert_bps / 10000, 4),
        configured=True,
    )


def alert_to_read(event: BudgetEvent, tz: tzinfo, budget_cents: int = 0) -> AlertEventRead:
    # 优先用事件触发时冻结的预算快照；历史行无快照（0）时回退当前预算
    snapshot_budget = event.budget_amount_cents or budget_cents
    return AlertEventRead(
        id=str(event.id or 0),
        level=event.level,
        period=event.period,
        threshold=round(event.threshold_bps / 10000, 4),
        actual=event.spent_cents,
        created_at=event.created_at.astimezone(tz),
        read=event.read,
        budget=snapshot_budget,
        revoked_at=event.revoked_at.astimezone(tz) if event.revoked_at else None,
    )


def wardrobe_item_to_read(view: WardrobeItemView, tz: tzinfo) -> WardrobeItemRead:
    item = view.item
    return WardrobeItemRead(
        id=str(item.id or 0),
        name=item.name,
        price=item.price_cents,
        purchased_at=item.purchased_at.astimezone(tz),
        first_worn_at=item.first_worn_at.astimezone(tz) if item.first_worn_at else None,
        image_hash=item.image_hash,
        image_url=item.image_url,
        category_id=str(item.category_id) if item.category_id is not None else None,
        daily_cost=view.daily_cost_cents,
        days_since=view.days_since,
        worn_timeline=[
            WardrobeTimelineRead(at=event.at.astimezone(tz), label=event.label)
            for event in view.timeline
        ],
        deleted_at=item.deleted_at.astimezone(tz) if item.deleted_at else None,
    )


def intent_to_read(view: PurchaseIntentView, tz: tzinfo) -> PurchaseIntentRead:
    intent = view.intent
    return PurchaseIntentRead(
        id=str(intent.id or 0),
        item_name=intent.item_name,
        price=intent.price_cents,
        image_url=intent.image_url,
        link=intent.link,
        reason=intent.reason,
        status=intent.status.value,
        cooling_ends_at=intent.cooling_ends_at.astimezone(tz) if intent.cooling_ends_at else None,
        decision=intent.decision.value if intent.decision else None,
        deferred_once=intent.deferred_once,
        created_at=intent.created_at.astimezone(tz) if intent.created_at else None,
        remaining_seconds=view.remaining_seconds,
        expired=view.expired,
    )


def similar_item_to_read(view: SimilarItemView, tz: tzinfo) -> SimilarItemRead:
    return SimilarItemRead(
        item_id=str(view.item_id),
        name=view.name,
        similarity=view.similarity,
        daily_cost=view.daily_cost_cents,
        purchased_at=view.purchased_at.astimezone(tz),
        category_id=str(view.category_id) if view.category_id is not None else None,
    )


def persuasion_to_read(result: PersuasionResult) -> PersuasionRead:
    return PersuasionRead(
        text=result.text,
        persona=result.persona,
        degraded=result.degraded,
        work_hours=result.work_hours,
    )


# BatchClassifyRead 引用后定义的 RuleRead，模块加载完成后重建一次模型
BatchClassifyRead.model_rebuild()
