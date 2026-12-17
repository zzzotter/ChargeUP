"""领域实体（纯 dataclass，不依赖 ORM）。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from app.domain.enums import (
    AlertLevel,
    BudgetState,
    CategorySource,
    CategoryType,
    Decision,
    Direction,
    IntentStatus,
    Persona,
    Source,
)
from app.domain.errors import InvalidStateTransition, ValidationError
from app.domain.money import require_positive_cents
from app.domain.time import as_utc, now_utc

_PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def validate_http_link(value: str | None) -> str | None:
    """购买意图外链仅允许 http/https 且必须包含主机名，拒绝 javascript:/data: 等危险协议。"""
    if value is None:
        return None
    candidate = value.strip()
    if not candidate:
        return None
    if len(candidate) > 1024:
        raise ValidationError("链接过长")
    parsed = urlsplit(candidate)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValidationError("链接仅支持 http:// 或 https:// 地址")
    return candidate


@dataclass(slots=True)
class Transaction:
    """交易。amount_cents 恒为非负整数分，收支方向由 direction 表达。"""

    source: Source
    external_id: str
    amount_cents: int
    direction: Direction
    occurred_at: datetime
    merchant: str = ""
    note: str = ""
    category_id: int | None = None
    category_source: CategorySource | None = None
    refund_of_transaction_id: int | None = None
    # 用户人工取消退款关联后置 True：后续自动配对不再把该收入判为退款
    refund_link_suppressed: bool = False
    is_duplicate: bool = False
    id: int | None = None
    deleted_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.source, Source):
            self.source = Source(self.source)
        if not isinstance(self.direction, Direction):
            self.direction = Direction(self.direction)
        self.amount_cents = require_positive_cents(self.amount_cents)
        self.external_id = (self.external_id or "").strip()
        if not self.external_id:
            raise ValidationError("external_id 不能为空")
        self.merchant = (self.merchant or "").strip()
        self.note = (self.note or "").strip()
        if self.category_id is None:
            # 未分类必然没有来源；避免出现「无分类却有来源」的矛盾数据
            self.category_source = None
        elif self.category_source is not None and not isinstance(
            self.category_source, CategorySource
        ):
            self.category_source = CategorySource(self.category_source)
        self.occurred_at = as_utc(self.occurred_at)
        if self.deleted_at is not None:
            self.deleted_at = as_utc(self.deleted_at)

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None

    @property
    def is_expense(self) -> bool:
        return self.direction is Direction.EXPENSE

    def soft_delete(self, at: datetime | None = None) -> None:
        if self.deleted_at is None:
            self.deleted_at = as_utc(at or now_utc())


@dataclass(slots=True)
class Category:
    name: str
    type: CategoryType
    is_system: bool = False
    color: str | None = None
    is_active: bool = True
    id: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.type, CategoryType):
            self.type = CategoryType(self.type)
        self.name = (self.name or "").strip()
        if not self.name:
            raise ValidationError("分类名称不能为空")
        if len(self.name) > 64:
            raise ValidationError("分类名称过长")
        self.color = (self.color or "").strip() or None
        if self.color is not None and len(self.color) > 16:
            raise ValidationError("分类颜色值过长")

    @property
    def is_builtin(self) -> bool:
        """内置分类（随系统播种）对应用户侧的 BUILTIN 来源。"""
        return self.is_system


@dataclass(slots=True)
class CategoryRule:
    """分类规则。用户规则优先级永远高于内置词库。"""

    keyword: str
    category_id: int
    is_builtin: bool = False
    priority: int = 0
    is_active: bool = True
    id: int | None = None

    def __post_init__(self) -> None:
        self.keyword = (self.keyword or "").strip()
        if not self.keyword:
            raise ValidationError("规则关键词不能为空")
        if len(self.keyword) > 64:
            raise ValidationError("规则关键词过长")
        if self.category_id is None:
            raise ValidationError("规则必须关联分类")
        self.is_active = bool(self.is_active)


@dataclass(slots=True)
class Budget:
    """预算。阈值用基点（bps）存储，避免浮点误差：8000 = 80%。"""

    period: str
    amount_cents: int
    warn_bps: int = 8000
    alert_bps: int = 10000
    id: int | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        if not _PERIOD_RE.match(self.period or ""):
            raise ValidationError("period 必须为 YYYY-MM")
        self.amount_cents = require_positive_cents(self.amount_cents)
        if self.amount_cents == 0:
            raise ValidationError("预算金额必须大于 0")
        for name, value in (("warn_bps", self.warn_bps), ("alert_bps", self.alert_bps)):
            if not 0 < value <= 10000:
                raise ValidationError(f"{name} 必须在 1..10000 之间")
        if self.warn_bps > self.alert_bps:
            raise ValidationError("warn 阈值不能高于 alert 阈值")


@dataclass(slots=True)
class BudgetEvent:
    """预警事件。(period, level) 唯一，同一周期同一级别只有一行。

    支出回落到阈值以下时写入 revoked_at（历史保留、不再生效）；
    再次越过阈值时清除 revoked_at 重新激活，避免重复插入或重复提醒。
    """

    budget_id: int
    period: str
    level: AlertLevel
    spent_cents: int
    # 触发（或重新激活）时的预算金额快照；0 表示历史数据无快照，展示时回退当前预算
    budget_amount_cents: int = 0
    created_at: datetime = field(default_factory=now_utc)
    threshold_bps: int = 0
    read: bool = False
    id: int | None = None
    revoked_at: datetime | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.level, AlertLevel):
            self.level = AlertLevel(self.level)
        self.spent_cents = require_positive_cents(self.spent_cents)
        if int(self.budget_amount_cents) < 0:
            raise ValidationError("budget_amount_cents 不能为负")
        self.budget_amount_cents = int(self.budget_amount_cents)
        if not 0 <= self.threshold_bps <= 10000:
            raise ValidationError("threshold_bps 必须在 0..10000 之间")
        self.created_at = as_utc(self.created_at)
        if self.revoked_at is not None:
            self.revoked_at = as_utc(self.revoked_at)

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None

    def mark_read(self, read: bool = True) -> None:
        self.read = bool(read)


@dataclass(slots=True)
class BudgetReport:
    """预算执行情况（由领域服务计算，接口层直接序列化）。"""

    period: str
    amount_cents: int
    spent_cents: int
    remaining_cents: int
    used_bps: int
    warn_bps: int
    alert_bps: int
    state: BudgetState
    emitted_levels: tuple[AlertLevel, ...] = ()


@dataclass(frozen=True, slots=True)
class ImportFailure:
    """导入失败行（原始片段已脱敏）。"""

    row_number: int
    reason: str
    raw: str | None = None

    def as_dict(self) -> dict:
        payload = {"rowNumber": self.row_number, "reason": self.reason}
        if self.raw:
            payload["raw"] = self.raw
        return payload


@dataclass(slots=True)
class ImportRecord:
    """一次导入的历史记录（前端 P04 导入历史 / P05 报告详情）。"""

    filename: str
    source: Source
    recognized: int
    skipped_header_rows: int
    duplicated: int
    failed: int
    created: int
    duration_ms: int
    encoding: str = "utf-8"
    failures: tuple[ImportFailure, ...] = field(default_factory=tuple)
    id: int | None = None
    created_at: datetime | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.source, Source):
            self.source = Source(self.source)
        for name in ("recognized", "skipped_header_rows", "duplicated", "failed", "created"):
            value = getattr(self, name)
            if value < 0:
                raise ValidationError(f"{name} 不能为负")
        if self.duration_ms < 0:
            raise ValidationError("duration_ms 不能为负")
        self.filename = (self.filename or "").strip() or "upload.csv"
        self.failures = tuple(self.failures)


@dataclass(slots=True)
class UserSettings:
    """用户设置（时薪、人设、模块开关、账单起始日）。

    hourly_rate_cents 为空表示不参与工时换算；
    billing_cycle_start_day 为账期起始日（1–28），1 等价自然月（BE-06）。
    """

    hourly_rate_cents: int | None = None
    persona: Persona = Persona.RATIONAL
    module_wardrobe: bool = True
    module_intents: bool = True
    module_feedback: bool = True
    billing_cycle_start_day: int = 1
    id: int | None = None
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.persona, Persona):
            self.persona = Persona(self.persona)
        if self.hourly_rate_cents is not None:
            self.hourly_rate_cents = require_positive_cents(self.hourly_rate_cents)
        if (
            isinstance(self.billing_cycle_start_day, bool)
            or not isinstance(self.billing_cycle_start_day, int)
            or not 1 <= self.billing_cycle_start_day <= 28
        ):
            raise ValidationError("账单起始日必须在 1 到 28 之间")

    def modules(self) -> dict[str, bool]:
        return {
            "wardrobe": self.module_wardrobe,
            "intents": self.module_intents,
            "feedback": self.module_feedback,
        }


@dataclass(slots=True)
class WardrobeItem:
    """消费档案中的物品（P1）。价格允许为 0，日均成本按 max(1, 天数) 兜底。"""

    name: str
    price_cents: int
    purchased_at: datetime
    first_worn_at: datetime | None = None
    category_id: int | None = None
    image_hash: str | None = None
    image_url: str | None = None
    id: int | None = None
    deleted_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        self.name = (self.name or "").strip()
        if not self.name:
            raise ValidationError("物品名称不能为空")
        if len(self.name) > 255:
            raise ValidationError("物品名称过长")
        self.price_cents = require_positive_cents(self.price_cents)
        if self.purchased_at.tzinfo is None or self.purchased_at.utcoffset() is None:
            raise ValidationError("购入时间必须包含时区偏移（例如 +08:00）")
        self.purchased_at = as_utc(self.purchased_at)
        if self.first_worn_at is not None:
            if self.first_worn_at.tzinfo is None or self.first_worn_at.utcoffset() is None:
                raise ValidationError("首次穿着时间必须包含时区偏移（例如 +08:00）")
            self.first_worn_at = as_utc(self.first_worn_at)
            if self.first_worn_at < self.purchased_at:
                raise ValidationError("首次穿着日期不能早于购入日期")
        self.image_hash = (self.image_hash or "").strip() or None
        if self.image_hash is not None and len(self.image_hash) > 128:
            raise ValidationError("图片哈希过长")
        self.image_url = (self.image_url or "").strip() or None
        if self.image_url is not None and len(self.image_url) > 1024:
            raise ValidationError("图片地址过长")
        if self.deleted_at is not None:
            self.deleted_at = as_utc(self.deleted_at)

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None

    def daily_cost_cents(self, days_since: int) -> int:
        """price / max(1, daysSince)，四舍五入到整数分。"""
        days = max(1, int(days_since))
        return (self.price_cents + days // 2) // days

    def soft_delete(self, at: datetime | None = None) -> None:
        if self.deleted_at is None:
            self.deleted_at = as_utc(at or now_utc())


@dataclass(slots=True)
class PurchaseIntent:
    """购买意图（P2）。状态机：CREATED -> COOLING_DOWN -> DECIDED，延期仅一次。"""

    item_name: str
    price_cents: int
    image_url: str | None = None
    link: str | None = None
    reason: str | None = None
    status: IntentStatus = IntentStatus.CREATED
    cooling_ends_at: datetime | None = None
    decision: Decision | None = None
    deferred_once: bool = False
    version: int = 0
    id: int | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, IntentStatus):
            self.status = IntentStatus(self.status)
        if self.decision is not None and not isinstance(self.decision, Decision):
            self.decision = Decision(self.decision)
        self.item_name = (self.item_name or "").strip()
        if not self.item_name:
            raise ValidationError("意图名称不能为空")
        if len(self.item_name) > 255:
            raise ValidationError("意图名称过长")
        self.price_cents = require_positive_cents(self.price_cents)
        if self.price_cents <= 0:
            raise ValidationError("价格必须大于 0")
        self.image_url = (self.image_url or "").strip() or None
        if self.image_url is not None and len(self.image_url) > 1024:
            raise ValidationError("图片地址过长")
        self.link = validate_http_link(self.link)
        self.reason = (self.reason or "").strip() or None
        if self.reason is not None and len(self.reason) > 2000:
            raise ValidationError("购买理由过长")
        if self.cooling_ends_at is not None:
            self.cooling_ends_at = as_utc(self.cooling_ends_at)
        if self.created_at is not None:
            self.created_at = as_utc(self.created_at)
        if self.updated_at is not None:
            self.updated_at = as_utc(self.updated_at)

    @property
    def is_decided(self) -> bool:
        return self.status is IntentStatus.DECIDED

    def start_cooling(self, now: datetime, hours: int = 48) -> None:
        if self.status is not IntentStatus.CREATED:
            raise InvalidStateTransition("只有 CREATED 状态的意图可以进入冷静期")
        self.status = IntentStatus.COOLING_DOWN
        self.cooling_ends_at = as_utc(now) + timedelta(hours=hours)
        self.updated_at = as_utc(now)

    def defer(self, now: datetime, hours: int = 48) -> None:
        if self.status is not IntentStatus.COOLING_DOWN:
            raise InvalidStateTransition("只有冷静期中的意图可以延期")
        if self.deferred_once:
            raise InvalidStateTransition("延期仅可使用一次")
        base = max(as_utc(now), self.cooling_ends_at or as_utc(now))
        self.cooling_ends_at = base + timedelta(hours=hours)
        self.deferred_once = True
        self.updated_at = as_utc(now)

    def decide(self, decision: Decision, now: datetime, hours: int = 48) -> None:
        if self.status is IntentStatus.DECIDED:
            raise InvalidStateTransition("该意图已完成决策")
        if self.status is not IntentStatus.COOLING_DOWN:
            raise InvalidStateTransition("意图尚未进入冷静期，不能直接决策")
        if decision is Decision.DEFERRED:
            self.defer(now, hours)
            return
        self.decision = decision
        self.status = IntentStatus.DECIDED
        self.updated_at = as_utc(now)
