/**
 * 前后端共享的数据契约（对应设计基线 §7.3 / §7.4）
 * 后端 FastAPI 的响应结构需要与此一致，字段名为 lowerCamelCase。
 */

export type TxSource = "ALIPAY" | "WECHAT" | "SCREENSHOT" | "MANUAL";
export type TxDirection = "EXPENSE" | "INCOME" | "TRANSFER";
export type TxStatus = "classified" | "uncategorized" | "refund" | "duplicate";
export type CategoryTone = "coral" | "mint" | "lilac" | "clay" | "default";
export type CategoryType = "EXPENSE" | "INCOME";
/** 规则来源：用户规则优先于内置词库（§F-P0-04） */
export type RuleSource = "USER" | "BUILTIN";
export type MatchedBy = "RULE" | "BUILTIN" | null;

export type Category = {
  id: string;
  name: string;
  tone: CategoryTone;
};

/** GET /categories 的返回项 */
export type CategoryWithCount = {
  id: string;
  name: string;
  type: CategoryType;
  tone: CategoryTone;
  isBuiltin: boolean;
  /** 停用状态：停用后不参与新建归类，历史交易仍显示原分类名（FE-02） */
  isActive: boolean;
  ruleCount: number;
  transactionCount: number;
};

export type CategoryRule = {
  id: string;
  keyword: string;
  categoryId: string;
  source: RuleSource;
  /** 启用状态：停用后不再参与自动归类，可随时恢复（12.17 FE-5） */
  isActive: boolean;
};

export type Transaction = {
  id: string;
  /** ISO 8601 带时区，如 2026-11-24T18:20:11+08:00 */
  occurredAt: string;
  merchant: string;
  /** null 表示未分类（进收件箱） */
  categoryId: string | null;
  source: TxSource;
  /** 整数「分」，非负；方向由 direction 决定 */
  amount: number;
  direction: TxDirection;
  status: TxStatus;
  note?: string;
  /** 外部交易单号（CSV 导入用）；手动/截图记录由系统生成 */
  externalId?: string | null;
  /** 退款行指向被退的原始交易（金额相反、7 天内） */
  refundOfTransactionId?: string | null;
  /** 软删除标记；有值即视为已移入回收 */
  deletedAt?: string | null;
  /** 最近一次编辑时间 */
  updatedAt?: string | null;
};

/** 编辑交易时允许修改的字段（来源、external_id、方向为转账时不可改） */
export type TransactionPatch = {
  merchant?: string;
  amount?: number;
  categoryId?: string | null;
  occurredAt?: string;
  note?: string | null;
  direction?: "EXPENSE" | "INCOME";
  /** 显式传 false 可取消疑似重复标记 */
  isDuplicate?: boolean;
};

/** 账本筛选条件，直接映射到 URL 查询参数 */
export type LedgerFilters = {
  /** "YYYY-MM"；空字符串表示不限月份 */
  month: string;
  source: TxSource | "ALL";
  /** "ALL" | 分类 id | "NONE"（未分类） */
  categoryId: string | "ALL" | "NONE";
  keyword: string;
  /** 方向筛选；TRANSFER 单列，默认不参与支出统计 */
  direction: TxDirection | "ALL";
};

export type TxQuery = LedgerFilters & { page: number; pageSize: number };

export type Page<T> = {
  items: T[];
  page: number;
  pageSize: number;
  total: number;
};

export type TxPage = Page<Transaction>;

/** 月度汇总（总额法，BE-07 / §2.2）：支出全额、退款计入收入、净结余 = 支出 − 收入 */
export type MonthSummary = {
  totalExpense: number;
  /** 消费口径实际花费：支出减去归集到原单的全部实际退款（预算/预警基数） */
  actualExpense: number;
  totalIncome: number;
  /** 净流出（现金流口径；字段名沿用 netBalance）= 总支出 − 总收入；仅用于展示，不参与预算 */
  netBalance: number;
  uncategorized: number;
  duplicate: number;
  /** 不计收支的转账笔数（单独统计） */
  excludedTransferCount: number;
  /** 计入总收入那部分退款的笔数（旧口径：被剔除的退款笔数） */
  refundIncomeCount: number;
  /** @deprecated 过渡别名，与 refundIncomeCount 同值 */
  excludedRefundCount: number;
};

export type NewTransactionInput = {
  merchant: string;
  amount: number;
  direction: "EXPENSE" | "INCOME";
  occurredAt: string;
  categoryId: string | null;
  note?: string | null;
};

export type CategorySuggestion = {
  categoryId: string | null;
  matchedBy: MatchedBy;
  keyword: string | null;
};

/** POST /category-rules/test 的返回（干跑，不写库） */
export type RuleTestResult = CategorySuggestion & {
  categoryName: string | null;
  /** 命中规则来源，便于说明「用户规则优先」 */
  source: RuleSource | null;
};

export type InboxResult = Page<Transaction>;

/** GET /stats/monthly —— 趋势图数据 */
export type TrendPoint = {
  /** "YYYY-MM" */
  month: string;
  expense: number;
};

/** GET /stats/categories —— 分类支出分布（仅支出计入，转账不计入；总额法不扣减退款） */
export type CategorySlice = {
  categoryId: string | null;
  name: string;
  amount: number;
  /** 0..1，前端自行格式化为百分比 */
  ratio: number;
};

/** 月度预算与双阈值（阈值是比例，0.8 = 80%；后端约束 0 < warn < alert ≤ 1） */
export type Budget = {
  /** "YYYY-MM"：这条预算归属的账期（后端 GET /budget 返回，PUT 时回传，避免跨月写错月） */
  month: string;
  /** 未设置预算时为 null，需结合 configured 判断，不能当作 0 元或占位默认值 */
  amount: number | null;
  /** false 表示该账期尚未设置预算（amount 为 null，阈值为系统默认） */
  configured: boolean;
  warnThreshold: number;
  alertThreshold: number;
};

export type AlertLevel = "WARN" | "ALERT";
/** 跨阈值事件：同一 period + level 只允许一条（§F-P0-06） */
export type AlertEvent = {
  id: string;
  level: AlertLevel;
  /** "YYYY-MM" */
  period: string;
  /** 触发时的阈值比例，如 0.8 */
  threshold: number;
  /** 触发时的支出（分） */
  actual: number;
  /** 触发时的预算（分） */
  budget: number;
  createdAt: string;
  read: boolean;
  /** 撤销时间；为空表示当前仍生效，非空表示已撤销的历史事件 */
  revokedAt?: string | null;
};

/** 一笔未关联收入可对应的支出原单候选（人工确认用） */
export type RefundCandidate = {
  originalId: string;
  merchant: string;
  /** 原单金额（分） */
  amount: number;
  occurredAt: string;
  /** 当前剩余可退金额（分） */
  remaining: number;
  /** EXACT 商户精确相等；BRAND 品牌简称⊂公司全称（低可信度） */
  relation: "EXACT" | "BRAND";
  deltaDays: number;
};

export type BatchClassifyInput = {
  ids: string[];
  categoryId: string;
  /** 同时为该商户沉淀一条用户规则 */
  createRule?: { keyword: string };
};

export type BatchClassifyResult = {
  updated: number;
  rule: CategoryRule | null;
  /** 后端逐条失败原因（如「分类类型与收支方向不一致」）；开发桩不返回该字段 */
  failed?: Array<{ id: string; reason: string }>;
  /** 本次是否新建了关键词规则；开发桩不返回该字段 */
  ruleCreated?: boolean;
};

/** POST /transactions/batch-soft-delete 的返回（§5.1） */
export type BatchSoftDeleteResult = {
  /** 实际写入 deletedAt 的条数；不存在或已删除的 id 不计入 */
  deleted: number;
};

/** 规范化后的单字段错误（两端统一） */
export type FieldError = {
  field: string;
  reason: string;
};

/** 后端 422 的 details 对象（FastAPI 原生格式） */
export type BackendErrorDetails = {
  requestId?: string;
  errors?: Array<{
    loc: Array<string | number>;
    type: string;
    msg: string;
  }>;
};

/** 前端开发桩的 details 数组 */
export type DevErrorDetails = Array<{ field: string; reason: string }>;

export type ApiErrorBody = {
  code: string;
  message: string;
  /** 可能是对象（后端）或数组（开发桩）或 undefined */
  details?: BackendErrorDetails | DevErrorDetails;
};

/* ------------------------------------------------------------ 账单导入（CSV） */

export type ImportSource = "ALIPAY" | "WECHAT";
export type ImportRowStatus = "new" | "duplicate" | "failed";

/** 解析后的一行：status 由「解析结果 + 库内去重」共同决定 */
export type ImportParsedRow = {
  /** 文件中的行号（1 起，含表头） */
  rowNumber: number;
  occurredAt: string | null;
  merchant: string;
  note: string | null;
  /** 整数「分」 */
  amount: number | null;
  direction: TxDirection | null;
  externalId: string | null;
  status: ImportRowStatus;
  /** 失败或跳过原因，直接展示给用户 */
  reason?: string;
};

export type CsvPreview = {
  fileName: string;
  size: number;
  source: ImportSource | null;
  /** 表头行数（跳过的非数据行） */
  skippedHeaderRows: number;
  totalRows: number;
  newCount: number;
  duplicated: number;
  failed: number;
  rows: ImportParsedRow[];
};

export type ImportResult = {
  importId: string;
  fileName: string;
  source: ImportSource;
  created: number;
  duplicated: number;
  failed: number;
  createdAt: string;
};

export type ImportRecord = ImportResult;

/** 真实后端 POST /imports/csv 的返回（解析 + 入库一次完成） */
export type ImportFailure = {
  rowNumber: number;
  reason: string;
  raw?: string | null;
};

export type ImportReport = {
  importId: string;
  recognized: number;
  skippedHeaderRows: number;
  duplicated: number;
  failed: number;
  created: number;
  failures: ImportFailure[];
  durationMs: number;
};

/* ------------------------------------------------------------ P1 物品档案 */

/** 排序字段（§7.2）：前缀 `-` 表示降序 */
export type WardrobeSortField = "purchasedAt" | "dailyCost" | "category";

/**
 * 物品档案（P1）。严格对齐 §7.4：
 * dailyCost = price / max(1, daysSince(firstWornAt))，单位为整数「分」。
 */
export type WardrobeItem = {
  id: string;
  name: string;
  /** 购入价，整数「分」；允许为 0（日均成本随之为 0） */
  price: number;
  purchasedAt: string;
  firstWornAt: string | null;
  categoryId: string | null;
  /** 图片内容哈希（上传接口返回），用于「同一张图」去重提示 */
  imageHash: string | null;
  /** 服务端保存后的图片地址，直接用于 <img src>；null 表示没传图 */
  imageUrl: string | null;
  /** 日均成本，整数「分」 */
  dailyCost: number;
  /** 已穿天数；首穿日期为空或为未来日期时兜底为 1 */
  daysSince: number;
  deletedAt: string | null;
  /** 后端扩展字段（P13 详情/时间线用），列表页不依赖 */
  wornTimeline?: Array<{ at: string; label: string }>;
};

export type NewWardrobeItemInput = {
  name: string;
  /** 整数「分」 */
  price: number;
  purchasedAt: string;
  categoryId: string | null;
  firstWornAt?: string | null;
  /** 图片内容哈希（服务端上传接口返回） */
  imageHash?: string | null;
  /** 上传接口返回的图片地址；与 imageHash 一起提交 */
  imageUrl?: string | null;
};

/** POST /wardrobe-items/image 的返回（§5.2）：地址可直接用于 <img src> */
export type WardrobeImageUpload = {
  imageUrl: string;
  imageHash: string;
};

export type WardrobeQuery = {
  q?: string;
  /** 带符号的排序串，如 `-dailyCost` */
  sort?: string;
  page?: number;
  pageSize?: number;
};

/* ------------------------------------------------------------------ 设置 */

export type ModuleKey = "wardrobe" | "intents" | "feedback";
export type Modules = Record<ModuleKey, boolean>;
export type Persona = "DIRECT" | "GENTLE" | "RATIONAL";

/** GET /settings：P1/P2 模块开关由前端据此隐藏入口（§9.2 Q9） */
export type UserSettings = {
  /** 时薪（整数分）；null 表示不参与工时换算 */
  hourlyRate: number | null;
  persona: Persona;
  modules: Modules;
  /** 账单起始日（1–28）：1 = 自然月（BE-06） */
  billingCycleStartDay: number;
};

/* ------------------------------------------------------------ P2 购买意图 */

/** 状态机不可逆：CREATED → COOLING_DOWN → DECIDED（延期不回退，只置 deferredOnce） */
export type IntentStatus = "CREATED" | "COOLING_DOWN" | "DECIDED";
/** DEFERRED 为一次性延期，仍须最终决策为 BOUGHT / ABANDONED */
export type Decision = "BOUGHT" | "ABANDONED" | "DEFERRED";

/** 购买意图（§7.4）。金额为整数「分」 */
export type PurchaseIntent = {
  id: string;
  itemName: string;
  price: number;
  imageUrl: string | null;
  link: string | null;
  reason: string | null;
  status: IntentStatus;
  coolingEndsAt: string | null;
  decision: Decision | null;
  deferredOnce: boolean;
  createdAt: string | null;
  /** 后端扩展：倒计时辅助（列表直接展示，避免前端时钟漂移） */
  remainingSeconds?: number;
  expired?: boolean;
};

export type NewPurchaseIntentInput = {
  itemName: string;
  /** 整数「分」，必须大于 0 */
  price: number;
  imageUrl?: string | null;
  link?: string | null;
  reason?: string | null;
};

export type IntentQuery = {
  status?: IntentStatus;
  page?: number;
  pageSize?: number;
};

/** POST /purchase-intents/{id}/similar 的返回项（§7.4 SimilarMatch） */
export type SimilarMatch = {
  itemId: string;
  name: string;
  /** 0..1 */
  similarity: number;
  /** 日均成本（整数分），口径为购入价 ÷ 购入至今的天数 */
  dailyCost: number;
  purchasedAt: string;
  /** 后端扩展：物品所属分类 */
  categoryId?: string | null;
};

/**
 * POST /purchase-intents/{id}/persuasion 的返回（§7.4 Persuasion）。
 * `degraded = true` 表示 AI 不可用/超时，正文为服务端模板文案（Q8：前端只判 degraded）。
 */
export type Persuasion = {
  text: string;
  /** 服务端实际采用的人设（请求未指定时为设置中的默认人设） */
  persona: Persona;
  degraded: boolean;
  /** 价格折算成多少小时工资；未设置时薪时为 null */
  workHours: number | null;
};
