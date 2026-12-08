"""冻结契约常量（唯一事实来源）。

来源：`docs/frontend/day1/页面清单-用户流程-线框.docx` §7（2026-11-28 三方决定冻结）。
- §7.3 枚举（已标冻结）
- §7.4 TS 类型（字段集合）
- §7.5 错误码
- §7.2 端点清单

契约变更时只改本文件；用例与校验器都从这里取值，避免断言散落。
"""

from __future__ import annotations

CONTRACT_VERSION = "day1-page-list-2026-11-28"

# --------------------------------------------------------------------- 枚举（§7.3）
ENUMS: dict[str, frozenset[str]] = {
    "TxSource": frozenset({"ALIPAY", "WECHAT", "SCREENSHOT", "MANUAL"}),
    "Direction": frozenset({"EXPENSE", "INCOME", "TRANSFER"}),
    "CategoryType": frozenset({"EXPENSE", "INCOME"}),
    "IntentStatus": frozenset({"CREATED", "COOLING_DOWN", "DECIDED"}),
    "Decision": frozenset({"BOUGHT", "ABANDONED", "DEFERRED"}),
    "AlertLevel": frozenset({"WARN", "ALERT"}),
    "AlertStatus": frozenset({"UNREAD", "READ"}),
    "ModuleKey": frozenset({"wardrobe", "intents", "feedback"}),
    "Persona": frozenset({"DIRECT", "GENTLE", "RATIONAL"}),
    "CategorySource": frozenset({"RULE", "BUILTIN", "USER"}),
}

# --------------------------------------------------------------------- DTO（§7.4）
# 只列“契约明确要求存在”的字段；额外字段允许（超集），缺失即违约。
DTO_FIELDS: dict[str, tuple[str, ...]] = {
    "Page": ("items", "page", "pageSize", "total"),
    "Transaction": (
        "id",
        "source",
        "externalId",
        "merchant",
        "amount",
        "direction",
        "categoryId",
        "occurredAt",
        "note",
        "refundOfTransactionId",
        "categorySource",
        "deletedAt",
    ),
    "WardrobeItem": (
        "id",
        "name",
        "price",
        "purchasedAt",
        "firstWornAt",
        "categoryId",
        "imageHash",
        "dailyCost",
        "daysSince",
        "deletedAt",
    ),
    "PurchaseIntent": (
        "id",
        "itemName",
        "price",
        "imageUrl",
        "link",
        "reason",
        "status",
        "coolingEndsAt",
        "decision",
        "deferredOnce",
        "createdAt",
    ),
    "SimilarMatch": ("itemId", "name", "similarity", "dailyCost", "purchasedAt"),
    "Persuasion": ("text", "persona", "degraded", "workHours"),
    "Settings": ("hourlyRate", "persona", "modules"),
    "Modules": ("wardrobe", "intents", "feedback"),
    "ApiError": ("code", "message"),
}

# 金额字段（整数「分」）
MONEY_FIELDS = frozenset({"price", "dailyCost", "amount", "totalExpense", "totalIncome", "hourlyRate"})
# 时间字段（ISO 8601 带偏移）
TIME_FIELDS = frozenset(
    {"purchasedAt", "firstWornAt", "createdAt", "coolingEndsAt", "deletedAt", "occurredAt"}
)

# --------------------------------------------------------------------- 端点（§7.2）
ENDPOINTS: dict[str, str] = {
    # P1 物品档案
    "wardrobe_list": "/wardrobe-items",
    "wardrobe_create": "/wardrobe-items",
    "wardrobe_detail": "/wardrobe-items/{id}",
    "wardrobe_patch": "/wardrobe-items/{id}",
    "wardrobe_delete": "/wardrobe-items/{id}",
    # P2 购买意图
    "intent_list": "/purchase-intents",
    "intent_create": "/purchase-intents",
    "intent_detail": "/purchase-intents/{id}",
    "intent_cooling": "/purchase-intents/{id}/cooling",
    "intent_similar": "/purchase-intents/{id}/similar",
    "intent_persuasion": "/purchase-intents/{id}/persuasion",
    "intent_decision": "/purchase-intents/{id}/decision",
    "intent_defer": "/purchase-intents/{id}/defer",
    # 设置
    "settings": "/settings",
}

# 冻结契约中**不存在**的端点：用于反向断言，防止实现方擅自扩展
NON_CONTRACT_PATHS = frozenset(
    {
        "/ocr",
        "/ocr/recognize",
        "/screenshots",
        "/review",
        "/transactions/{id}/review",
        "/purchase-intents/{id}/review",
    }
)

# --------------------------------------------------------------------- 冻结契约的明确要求
# §7.4 ApiError.details 定义为 [{field, reason}] 数组；实现若返回对象，属契约偏差（B-01）。
ERROR_DETAILS_CONTRACT = "array"
# §7.4 Persuasion 必须包含 persona；缺少即为契约偏差（B-02）。
PERSUASION_REQUIRED = ("text", "persona", "degraded", "workHours")

# --------------------------------------------------------------------- 错误码（§7.5）
ERROR_CODES: dict[str, int] = {
    "VALIDATION_ERROR": 422,
    "DUPLICATE_RESOURCE": 409,
    "NOT_FOUND": 404,
    "HARD_DELETE_FORBIDDEN": 405,
    "MODULE_DISABLED": 409,
    "INVALID_STATE_TRANSITION": 409,
    "DEGRADED_TEMPLATE": 200,
}

# --------------------------------------------------------------------- 业务常量（SRS / 设计文档）
COOLING_HOURS_DEFAULT = 48
AI_TIMEOUT_SECONDS = 8
CLIP_SIMILARITY_THRESHOLD = 0.78  # 设计文档 O2，配置可覆盖
UPLOAD_MAX_BYTES = 5 * 1024 * 1024  # R-13 建议值（待冻结）
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100


def enum_values(name: str) -> frozenset[str]:
    try:
        return ENUMS[name]
    except KeyError as exc:  # pragma: no cover - 契约常量缺失属测试工程缺陷
        raise KeyError(f"契约中不存在枚举 {name}") from exc