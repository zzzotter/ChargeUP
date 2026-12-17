/**
 * 开发桩的服务端存储（仅被 app/api/dev/* 引用）
 * 后端 FastAPI 就绪后，整块删除。
 */
import type {
  AlertEvent,
  AlertLevel,
  BatchClassifyInput,
  BatchClassifyResult,
  Budget,
  CategoryRule,
  CategorySlice,
  CategoryTone,
  CategoryType,
  CategoryWithCount,
  CsvPreview,
  ImportFailure,
  ImportRecord,
  ImportReport,
  ImportSource,
  LedgerFilters,
  MonthSummary,
  NewPurchaseIntentInput,
  NewTransactionInput,
  NewWardrobeItemInput,
  Page,
  Persona,
  Persuasion,
  PurchaseIntent,
  RefundCandidate,
  RuleTestResult,
  SimilarMatch,
  Transaction,
  TransactionPatch,
  TrendPoint,
  TxPage,
  TxQuery,
  UserSettings,
  WardrobeItem,
  WardrobeQuery,
  IntentQuery,
} from "@/lib/api/types";
import { SEED_TRANSACTIONS } from "@/lib/fixtures";
import { dailyCostCents, dateDiffDays, daysSince, firstWornIsValid } from "@/lib/wardrobe";
import { similarityScore } from "@/lib/intents";
import { todayISO } from "@/lib/clock";
import { createHash } from "node:crypto";

export class StoreError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details?: Array<{ field: string; reason: string }>,
  ) {
    super(message);
    this.name = "StoreError";
  }
}

/** 进程内「数据库」：重启服务即回到种子数据 */
const DB: Transaction[] = [...SEED_TRANSACTIONS];

type CategoryRecord = {
  id: string;
  name: string;
  type: CategoryType;
  tone: CategoryTone;
  isBuiltin: boolean;
  /** 停用状态：停用后不参与新建归类的选择器，历史记录仍显示名称（FE-02） */
  isActive: boolean;
};

const CATEGORIES: CategoryRecord[] = [
  { id: "food", name: "餐饮", type: "EXPENSE", tone: "coral", isBuiltin: true, isActive: true },
  { id: "transport", name: "交通", type: "EXPENSE", tone: "mint", isBuiltin: true, isActive: true },
  { id: "shopping", name: "购物", type: "EXPENSE", tone: "lilac", isBuiltin: true, isActive: true },
  { id: "home", name: "居住", type: "EXPENSE", tone: "default", isBuiltin: true, isActive: true },
  { id: "fun", name: "娱乐", type: "EXPENSE", tone: "default", isBuiltin: true, isActive: true },
  { id: "salary", name: "工资", type: "INCOME", tone: "mint", isBuiltin: true, isActive: true },
];

type RuleRecord = {
  id: string;
  keyword: string;
  categoryId: string;
  source: "USER" | "BUILTIN";
  /** 启用状态（FE-5）：停用后不再参与自动归类，可随时恢复 */
  isActive: boolean;
};

/** 内置词库；用户规则优先于它（§F-P0-04） */
const RULES: RuleRecord[] = [
  { id: "r1", keyword: "星巴克", categoryId: "food", source: "BUILTIN", isActive: true },
  { id: "r2", keyword: "瑞幸", categoryId: "food", source: "BUILTIN", isActive: true },
  { id: "r3", keyword: "外卖", categoryId: "food", source: "BUILTIN", isActive: true },
  { id: "r4", keyword: "盒马", categoryId: "food", source: "BUILTIN", isActive: true },
  { id: "r5", keyword: "滴滴", categoryId: "transport", source: "BUILTIN", isActive: true },
  { id: "r6", keyword: "地铁", categoryId: "transport", source: "BUILTIN", isActive: true },
  { id: "r7", keyword: "优衣库", categoryId: "shopping", source: "BUILTIN", isActive: true },
  { id: "r8", keyword: "京东", categoryId: "shopping", source: "BUILTIN", isActive: true },
  { id: "r9", keyword: "房租", categoryId: "home", source: "BUILTIN", isActive: true },
  { id: "r10", keyword: "工资", categoryId: "salary", source: "BUILTIN", isActive: true },
];

/** 调试用：让下一次「列表」请求返回 500，便于验证前端错误态 */
let armedFailures = 0;

export function armFailure() {
  armedFailures += 1;
}

export function consumeFailure(): boolean {
  if (armedFailures <= 0) return false;
  armedFailures -= 1;
  return true;
}

const TONES: CategoryTone[] = ["coral", "mint", "lilac", "default"];

function orderedRules(): RuleRecord[] {
  const user = RULES.filter((rule) => rule.source === "USER");
  const builtin = RULES.filter((rule) => rule.source === "BUILTIN");
  return [...user, ...builtin];
}

function categoryOf(id: string | null): CategoryRecord | undefined {
  return id ? CATEGORIES.find((item) => item.id === id) : undefined;
}

function assertCategory(id: string): CategoryRecord {
  const found = categoryOf(id);
  if (!found) throw new StoreError(404, "NOT_FOUND", "分类不存在");
  return found;
}

function toCategoryWithCount(record: CategoryRecord): CategoryWithCount {
  return {
    id: record.id,
    name: record.name,
    type: record.type,
    tone: record.tone,
    isBuiltin: record.isBuiltin,
    isActive: record.isActive,
    ruleCount: RULES.filter((rule) => rule.categoryId === record.id).length,
    transactionCount: DB.filter((tx) => tx.categoryId === record.id && !tx.deletedAt).length,
  };
}

/* ------------------------------------------------------------------ 交易 */

/**
 * 交易属于哪个账期（BE-06）：账单起始日之外的日子归到上一个账期。
 * 桩里的账单时间都是 +08:00，这里固定按该偏移换算，和 APP_TIMEZONE 一致。
 */
function periodOf(occurredAt: string, startDay: number): string {
  const shifted = new Date(new Date(occurredAt).getTime() + 8 * 3_600_000);
  let year = shifted.getUTCFullYear();
  let month = shifted.getUTCMonth() + 1;
  if (startDay > 1 && shifted.getUTCDate() < startDay) {
    if (month === 1) {
      year -= 1;
      month = 12;
    } else {
      month -= 1;
    }
  }
  return `${year}-${String(month).padStart(2, "0")}`;
}

function matches(tx: Transaction, filters: LedgerFilters) {
  const keyword = filters.keyword.trim().toLowerCase();
  const direction = filters.direction ?? "ALL";
  if (tx.deletedAt) return false;
  if (
    filters.month &&
    periodOf(tx.occurredAt, USER_SETTINGS.billingCycleStartDay) !== filters.month
  )
    return false;
  if (filters.source !== "ALL" && tx.source !== filters.source) return false;
  if (direction !== "ALL" && tx.direction !== direction) return false;
  if (filters.categoryId === "NONE" && tx.categoryId !== null) return false;
  if (filters.categoryId !== "ALL" && filters.categoryId !== "NONE" && tx.categoryId !== filters.categoryId)
    return false;
  if (keyword && !tx.merchant.toLowerCase().includes(keyword)) return false;
  return true;
}

export function queryTransactions(query: TxQuery): TxPage {
  const filtered = DB.filter((tx) => matches(tx, query)).sort((a, b) =>
    b.occurredAt.localeCompare(a.occurredAt),
  );

  const total = filtered.length;
  const lastPage = Math.max(1, Math.ceil(total / query.pageSize));
  const page = Math.min(Math.max(1, query.page), lastPage);
  const start = (page - 1) * query.pageSize;

  return {
    items: filtered.slice(start, start + query.pageSize),
    page,
    pageSize: query.pageSize,
    total,
  };
}

/**
 * 某月支出的统一口径（总额法）：只算 EXPENSE，转账不计收支；
 * 退款计入收入、原支出保留，不再从支出中扣回。趋势图、分类分布都复用它。
 */
function monthExpense(month: string): number {
  // 总额法（BE-07）：支出全额计入，退款不再从支出里扣
  const startDay = USER_SETTINGS.billingCycleStartDay;
  return DB.filter(
    (tx) => !tx.deletedAt && periodOf(tx.occurredAt, startDay) === month,
  ).reduce((sum, tx) => (tx.direction === "EXPENSE" ? sum + tx.amount : sum), 0);
}

/**
 * 某月实际花费（消费口径）：原单支出减去归集到它的全部实际退款；
 * 退款可来自任意账期，累计以原单金额为上限；转账与普通收入不计。
 */
function monthActualExpense(month: string): number {
  const startDay = USER_SETTINGS.billingCycleStartDay;
  const refundByOriginal = new Map<string, number>();
  for (const tx of DB) {
    if (tx.deletedAt || tx.direction !== "INCOME" || !tx.refundOfTransactionId) continue;
    const original = DB.find(
      (item) =>
        item.id === tx.refundOfTransactionId &&
        !item.deletedAt &&
        item.direction === "EXPENSE",
    );
    if (!original) continue;
    const refunded = (refundByOriginal.get(original.id) ?? 0) + tx.amount;
    refundByOriginal.set(original.id, Math.min(original.amount, refunded));
  }
  return DB.filter(
    (tx) =>
      !tx.deletedAt &&
      tx.direction === "EXPENSE" &&
      periodOf(tx.occurredAt, startDay) === month,
  ).reduce(
    (sum, tx) => sum - Math.min(tx.amount, refundByOriginal.get(tx.id) ?? 0),
    0,
  );
}

function monthKeys(endMonth: string, count: number): string[] {
  const [year, month] = endMonth.split("-").map(Number);
  const keys: string[] = [];
  for (let index = count - 1; index >= 0; index -= 1) {
    const date = new Date(Date.UTC(year, month - 1 - index, 1));
    keys.push(`${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, "0")}`);
  }
  return keys;
}

export function summarizeMonth(month: string): MonthSummary {
  // 事件是「读到时懒评估」的：后端就绪后应改为在写入路径触发
  if (month) evaluateBudget(month);
  const startDay = USER_SETTINGS.billingCycleStartDay;
  const rows = DB.filter(
    (tx) => !tx.deletedAt && (!month || periodOf(tx.occurredAt, startDay) === month),
  );
  let totalIncome = 0;
  let uncategorized = 0;
  let duplicate = 0;
  let refundIncomeCount = 0;
  let excludedTransferCount = 0;
  for (const tx of rows) {
    if (tx.direction === "INCOME") {
      // 总额法：真实退款同样计入总收入
      totalIncome += tx.amount;
      if (
        tx.refundOfTransactionId &&
        DB.some((item) => item.id === tx.refundOfTransactionId && !item.deletedAt)
      ) {
        refundIncomeCount += 1;
      }
    }
    if (tx.categoryId === null && tx.direction !== "TRANSFER") uncategorized += 1;
    if (tx.status === "duplicate") duplicate += 1;
    if (tx.direction === "TRANSFER") excludedTransferCount += 1;
  }

  const totalExpense = monthExpense(month);
  return {
    totalExpense,
    actualExpense: monthActualExpense(month),
    totalIncome,
    netBalance: totalExpense - totalIncome,
    uncategorized,
    duplicate,
    excludedTransferCount,
    refundIncomeCount,
    excludedRefundCount: refundIncomeCount,
  };
}

export function monthlyTrend(month: string, months: number): TrendPoint[] {  const end = month || new Date().toISOString().slice(0, 7);
  return monthKeys(end, Math.min(Math.max(months, 1), 12)).map((key) => ({
    month: key,
    expense: monthExpense(key),
  }));
}

export function categoryBreakdown(month: string): CategorySlice[] {
  const totals = new Map<string | null, number>();

  for (const tx of DB) {
    if (tx.deletedAt) continue;
    if (month && periodOf(tx.occurredAt, USER_SETTINGS.billingCycleStartDay) !== month) continue;

    // 总额法：只按支出聚合，退款计入收入、不再冲减分类金额
    if (tx.direction === "EXPENSE") {
      totals.set(tx.categoryId, (totals.get(tx.categoryId) ?? 0) + tx.amount);
    }
  }

  const rows = [...totals.entries()]
    .filter(([, amount]) => amount > 0)
    .map(([categoryId, amount]) => ({
      categoryId,
      name: categoryOf(categoryId)?.name ?? "未分类",
      amount,
    }))
    .sort((a, b) => b.amount - a.amount);

  const total = rows.reduce((sum, row) => sum + row.amount, 0);
  return rows.map((row) => ({ ...row, ratio: total > 0 ? row.amount / total : 0 }));
}

export function insertTransaction(input: NewTransactionInput): Transaction {
  if (input.categoryId !== null) {
    const category = categoryOf(input.categoryId);
    if (!category) {
      throw new StoreError(422, "VALIDATION_ERROR", "字段校验失败", [
        { field: "categoryId", reason: "分类不存在" },
      ]);
    }
    // 对齐后端：停用分类不再用于新的归类（FE-02）
    if (!category.isActive) {
      throw new StoreError(422, "VALIDATION_ERROR", "字段校验失败", [
        { field: "categoryId", reason: `分类「${category.name}」已停用，不能用于新的归类` },
      ]);
    }
  }
  const created: Transaction = {
    id: `m${Date.now()}`,
    occurredAt: input.occurredAt,
    merchant: input.merchant.trim(),
    categoryId: input.categoryId,
    source: "MANUAL",
    amount: input.amount,
    direction: input.direction,
    status: input.categoryId ? "classified" : "uncategorized",
    note: input.note?.trim() ? input.note.trim() : undefined,
    externalId: null,
    refundOfTransactionId: null,
    deletedAt: null,
    updatedAt: null,
  };
  DB.unshift(created);
  return created;
}

/* ------------------------------------------------------- 单条交易：查/改/软删 */

export function getTransaction(id: string): Transaction {
  const tx = DB.find((item) => item.id === id && !item.deletedAt);
  if (!tx) throw new StoreError(404, "NOT_FOUND", "记录不存在或已移入回收");
  return tx;
}

const ISO_WITH_TZ = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?([+-]\d{2}:\d{2}|Z)$/;

export function updateTransaction(id: string, patch: TransactionPatch): Transaction {
  const tx = getTransaction(id);
  const details: Array<{ field: string; reason: string }> = [];

  if (patch.merchant !== undefined) {
    if (!patch.merchant.trim()) details.push({ field: "merchant", reason: "不能为空" });
    else if (patch.merchant.trim().length > 60) details.push({ field: "merchant", reason: "不能超过 60 字" });
  }
  if (patch.amount !== undefined) {
    if (!Number.isInteger(patch.amount) || patch.amount <= 0)
      details.push({ field: "amount", reason: "必须是大于 0 的整数「分」" });
  }
  if (patch.occurredAt !== undefined && !ISO_WITH_TZ.test(patch.occurredAt)) {
    details.push({ field: "occurredAt", reason: "需为带时区的 ISO 8601 时间" });
  }
  if (patch.categoryId !== undefined && patch.categoryId !== null) {
    const category = categoryOf(patch.categoryId);
    if (!category) {
      details.push({ field: "categoryId", reason: "分类不存在" });
    } else if (!category.isActive && patch.categoryId !== tx.categoryId) {
      // 编辑历史记录时保留原停用分类允许（FE-02），但不能再新归入停用分类
      details.push({
        field: "categoryId",
        reason: `分类「${category.name}」已停用，不能用于新的归类`,
      });
    }
  }
  if (patch.note !== undefined && patch.note !== null && patch.note.length > 200) {
    details.push({ field: "note", reason: "备注不能超过 200 字" });
  }
  if (patch.direction !== undefined && tx.direction === "TRANSFER") {
    details.push({ field: "direction", reason: "转账记录的方向不可修改" });
  }

  if (details.length > 0) {
    throw new StoreError(422, "VALIDATION_ERROR", "字段校验失败", details);
  }

  if (patch.merchant !== undefined) tx.merchant = patch.merchant.trim();
  if (patch.amount !== undefined) tx.amount = patch.amount;
  if (patch.occurredAt !== undefined) tx.occurredAt = patch.occurredAt;
  if (patch.note !== undefined) tx.note = patch.note?.trim() ? patch.note.trim() : undefined;
  if (patch.direction !== undefined && tx.direction !== "TRANSFER") tx.direction = patch.direction;
  if (patch.categoryId !== undefined) {
    tx.categoryId = patch.categoryId;
    if (tx.status !== "duplicate" && tx.status !== "refund") {
      tx.status = patch.categoryId ? "classified" : "uncategorized";
    }
  }
  if (patch.isDuplicate !== undefined) {
    tx.status = patch.isDuplicate
      ? "duplicate"
      : tx.refundOfTransactionId
        ? "refund"
        : tx.categoryId
          ? "classified"
          : "uncategorized";
  }

  tx.updatedAt = new Date().toISOString();
  return tx;
}

/** 软删除：只写 deletedAt，DELETE 硬删由后端拦截（§5.2） */
export function softDeleteTransaction(id: string): void {
  const tx = getTransaction(id);
  tx.deletedAt = new Date().toISOString();
  tx.updatedAt = tx.deletedAt;
}

/** 批量软删除（BE-03 / §5.1）：语义与单条一致，不存在或已删除的 id 不计入。 */
export function softDeleteTransactions(ids: string[]): { deleted: number } {
  const unique = [...new Set(ids)];
  const now = new Date().toISOString();
  let deleted = 0;
  for (const id of unique) {
    const tx = DB.find((item) => item.id === id && !item.deletedAt);
    if (!tx) continue;
    tx.deletedAt = now;
    tx.updatedAt = now;
    deleted += 1;
  }
  return { deleted };
}

/* ------------------------------------------------------------------ 分类 */

export function listCategories(type?: CategoryType | null): CategoryWithCount[] {
  return CATEGORIES.filter((item) => (type ? item.type === type : true)).map(toCategoryWithCount);
}

export function createCategory(input: { name: string; type: CategoryType }): CategoryWithCount {
  const name = input.name.trim();
  if (!name) throw new StoreError(422, "VALIDATION_ERROR", "分类名称不能为空");
  if (name.length > 12) throw new StoreError(422, "VALIDATION_ERROR", "分类名称不能超过 12 字");
  if (input.type !== "EXPENSE" && input.type !== "INCOME")
    throw new StoreError(422, "VALIDATION_ERROR", "type 必须是 EXPENSE 或 INCOME");
  if (CATEGORIES.some((item) => item.type === input.type && item.name === name))
    throw new StoreError(409, "DUPLICATE_RESOURCE", "同类型下已存在同名分类");

  const record: CategoryRecord = {
    id: `c${Date.now()}`,
    name,
    type: input.type,
    tone: TONES[CATEGORIES.length % TONES.length],
    isBuiltin: false,
    isActive: true,
  };
  CATEGORIES.push(record);
  return toCategoryWithCount(record);
}

export function renameCategory(id: string, name: string): CategoryWithCount {
  const record = assertCategory(id);
  const next = name.trim();
  if (!next) throw new StoreError(422, "VALIDATION_ERROR", "分类名称不能为空");
  if (next.length > 12) throw new StoreError(422, "VALIDATION_ERROR", "分类名称不能超过 12 字");
  if (CATEGORIES.some((item) => item.type === record.type && item.id !== id && item.name === next))
    throw new StoreError(409, "DUPLICATE_RESOURCE", "同类型下已存在同名分类");

  record.name = next;
  return toCategoryWithCount(record);
}

/** 停用 / 启用（FE-02）：内置分类只能停用，不能删除 */
export function setCategoryActive(id: string, isActive: boolean): CategoryWithCount {
  const record = assertCategory(id);
  record.isActive = isActive;
  return toCategoryWithCount(record);
}

export function deleteCategory(id: string): void {
  const record = assertCategory(id);
  if (record.isBuiltin) throw new StoreError(409, "CATEGORY_IS_BUILTIN", "内置分类不可删除");
  const used = DB.some((tx) => tx.categoryId === id && !tx.deletedAt);
  if (used) throw new StoreError(409, "CATEGORY_IN_USE", "该分类下仍有交易，请先迁移或改为其他分类");

  for (let index = RULES.length - 1; index >= 0; index -= 1) {
    if (RULES[index].categoryId === id) RULES.splice(index, 1);
  }
  CATEGORIES.splice(CATEGORIES.indexOf(record), 1);
}

/* ------------------------------------------------------------------ 规则 */

export function listRules(): CategoryRule[] {
  return orderedRules().map((rule) => ({ ...rule }));
}

export function createRule(input: { keyword: string; categoryId: string }): CategoryRule {
  const keyword = input.keyword.trim();
  if (!keyword) throw new StoreError(422, "VALIDATION_ERROR", "关键词不能为空");
  if (keyword.length > 20) throw new StoreError(422, "VALIDATION_ERROR", "关键词不能超过 20 字");
  assertCategory(input.categoryId);
  if (RULES.some((rule) => rule.keyword.toLowerCase() === keyword.toLowerCase()))
    throw new StoreError(409, "DUPLICATE_RESOURCE", "该关键词已存在规则");

  const rule: RuleRecord = {
    id: `r${Date.now()}`,
    keyword,
    categoryId: input.categoryId,
    source: "USER",
    isActive: true,
  };
  RULES.unshift(rule);
  return { ...rule };
}

export function deleteRule(id: string): void {
  const record = RULES.find((rule) => rule.id === id);
  if (!record) throw new StoreError(404, "NOT_FOUND", "规则不存在");
  if (record.source === "BUILTIN") throw new StoreError(409, "RULE_IS_BUILTIN", "内置词库规则不可删除");
  RULES.splice(RULES.indexOf(record), 1);
}

/** 启用/停用规则（FE-5）：内置规则也可停用，删除保护不变 */
export function setRuleActive(id: string, isActive: boolean): CategoryRule {
  const record = RULES.find((rule) => rule.id === id);
  if (!record) throw new StoreError(404, "NOT_FOUND", "规则不存在");
  record.isActive = Boolean(isActive);
  return { ...record };
}

/** 干跑：返回命中的规则与分类，不写库；停用的规则与分类都不参与命中（对齐后端 _match） */
export function testRule(name: string): RuleTestResult {
  const hit = orderedRules().find(
    (rule) =>
      rule.isActive &&
      categoryOf(rule.categoryId)?.isActive === true &&
      name.includes(rule.keyword),
  );
  if (!hit) return { categoryId: null, matchedBy: null, keyword: null, categoryName: null, source: null };
  return {
    categoryId: hit.categoryId,
    matchedBy: hit.source === "USER" ? "RULE" : "BUILTIN",
    keyword: hit.keyword,
    categoryName: categoryOf(hit.categoryId)?.name ?? null,
    source: hit.source,
  };
}

/* ------------------------------------------------------------------ 预算与预警 */

/**
 * 预算按账期（YYYY-MM）分别存储，对齐后端 budgets.period 唯一约束（F-08）。
 * 未设置的月份返回 configured=false 且 amount=null，与后端「未设置」口径一致。
 */
const DEFAULT_WARN = 0.8;
const DEFAULT_ALERT = 1;
const BUDGETS = new Map<string, Budget>();

const ALERTS: AlertEvent[] = [];

function budgetFor(month: string): Budget {
  return (
    BUDGETS.get(month) ?? {
      month,
      amount: null,
      configured: false,
      warnThreshold: DEFAULT_WARN,
      alertThreshold: DEFAULT_ALERT,
    }
  );
}

export function getBudget(month: string): Budget {
  return { ...budgetFor(month) };
}

/** 校验口径与后端 budgets._ratio_to_bps 一致：0 < 阈值 ≤ 1，且 warn < alert */
export function saveBudget(input: Partial<Budget> & { month: string }): Budget {
  const current = budgetFor(input.month);
  const next: Budget = {
    month: input.month,
    amount: input.amount ?? current.amount,
    configured: true,
    warnThreshold: input.warnThreshold ?? current.warnThreshold,
    alertThreshold: input.alertThreshold ?? current.alertThreshold,
  };

  const details: Array<{ field: string; reason: string }> = [];
  const amount = next.amount;
  if (amount === null || !Number.isInteger(amount) || amount <= 0) {
    details.push({ field: "amount", reason: "预算需为大于 0 的整数「分」" });
  }
  if (!(next.warnThreshold > 0) || next.warnThreshold > 1) {
    details.push({ field: "warnThreshold", reason: "预警线需大于 0 且不超过 100%" });
  }
  if (!(next.alertThreshold > 0) || next.alertThreshold > 1) {
    details.push({ field: "alertThreshold", reason: "告警线需大于 0 且不超过 100%" });
  }
  if (details.length === 0 && next.warnThreshold >= next.alertThreshold) {
    details.push({ field: "alertThreshold", reason: "告警线必须高于预警线" });
  }
  if (details.length > 0) {
    throw new StoreError(422, "VALIDATION_ERROR", "字段校验失败", details);
  }

  BUDGETS.set(next.month, next);
  return { ...next };
}

/** 跨阈值生成事件、回落撤销；同一 period + level 只保留一条（§F-P0-06，M-01） */
function evaluateBudget(month: string) {
  if (!month) return;
  const config = budgetFor(month);
  if (!config.configured || config.amount === null || config.amount <= 0) return;

  const spent = monthActualExpense(month);
  const budgetAmount = config.amount;
  const ratio = spent / budgetAmount;
  const nowIso = new Date().toISOString();
  const levels: Array<{ level: AlertLevel; threshold: number }> = [
    { level: "WARN", threshold: config.warnThreshold },
    { level: "ALERT", threshold: config.alertThreshold },
  ];

  for (const { level, threshold } of levels) {
    const existing = ALERTS.find((item) => item.period === month && item.level === level);
    const due = ratio >= threshold;
    if (due) {
      if (!existing) {
        ALERTS.unshift({
          id: `a${Date.now()}${level}`,
          level,
          period: month,
          threshold,
          actual: spent,
          budget: budgetAmount,
          createdAt: nowIso,
          read: false,
        });
      } else if (existing.revokedAt) {
        // 重新越线：清撤销并按新事件重置已读，刷新触发时数字
        existing.revokedAt = null;
        existing.actual = spent;
        existing.budget = budgetAmount;
        existing.read = false;
      }
    } else if (existing && !existing.revokedAt) {
      // 回落到阈值以下：撤销，历史行保留
      existing.revokedAt = nowIso;
    }
  }
}

export function listAlerts(
  query: { month?: string; page: number; pageSize: number; includeRevoked?: boolean },
): Page<AlertEvent> {
  const filtered = ALERTS.filter((item) => {
    if (query.month && item.period !== query.month) return false;
    // 默认只返回当前生效事件；includeRevoked 时连同已撤销历史一起返回（M-01）
    if (!query.includeRevoked && item.revokedAt) return false;
    return true;
  }).sort((a, b) => b.createdAt.localeCompare(a.createdAt));
  const total = filtered.length;
  const lastPage = Math.max(1, Math.ceil(total / query.pageSize));
  const page = Math.min(Math.max(1, query.page), lastPage);
  const start = (page - 1) * query.pageSize;

  return { items: filtered.slice(start, start + query.pageSize), page, pageSize: query.pageSize, total };
}

export function markAlertRead(id: string): AlertEvent {
  const event = ALERTS.find((item) => item.id === id);
  if (!event) throw new StoreError(404, "NOT_FOUND", "预警事件不存在");
  event.read = true;
  return event;
}

/* ------------------------------------------------ 人工退款关联（M-02） */

function merchantNamesRelated(left: string, right: string): boolean {
  const a = left.trim().toLowerCase();
  const b = right.trim().toLowerCase();
  return !!a && !!b && (a === b || a.includes(b) || b.includes(a));
}

function merchantNamesExact(left: string, right: string): boolean {
  return left.trim().toLowerCase() === right.trim().toLowerCase();
}

export function listRefundCandidates(incomeId: string): RefundCandidate[] {
  const income = getTransaction(incomeId);
  if (income.direction !== "INCOME") {
    throw new StoreError(422, "VALIDATION_ERROR", "只有收入交易可以查询退款原单候选");
  }
  const incomeDay = income.occurredAt.slice(0, 10);
  const candidates: RefundCandidate[] = [];
  for (const expense of DB) {
    if (expense.deletedAt || expense.direction !== "EXPENSE") continue;
    if (expense.occurredAt > income.occurredAt) continue;
    if (dateDiffDays(incomeDay, expense.occurredAt.slice(0, 10)) > 90) continue;
    if (!merchantNamesRelated(expense.merchant, income.merchant)) continue;
    const already = DB.filter(
      (t) =>
        !t.deletedAt &&
        t.direction === "INCOME" &&
        t.refundOfTransactionId === expense.id,
    ).reduce((sum, t) => sum + t.amount, 0);
    const remaining = Math.max(0, expense.amount - already);
    if (remaining < income.amount) continue;
    candidates.push({
      originalId: expense.id,
      merchant: expense.merchant,
      amount: expense.amount,
      occurredAt: expense.occurredAt,
      remaining,
      relation: merchantNamesExact(expense.merchant, income.merchant) ? "EXACT" : "BRAND",
      deltaDays: dateDiffDays(incomeDay, expense.occurredAt.slice(0, 10)),
    });
  }
  return candidates.sort((a, b) =>
    a.relation !== b.relation
      ? a.relation === "EXACT"
        ? -1
        : 1
      : a.deltaDays - b.deltaDays,
  );
}

export function linkRefund(incomeId: string, originalId: string): Transaction {
  const income = getTransaction(incomeId);
  if (income.direction !== "INCOME") {
    throw new StoreError(422, "VALIDATION_ERROR", "只有收入交易可以关联退款原单");
  }
  const original = DB.find((t) => t.id === originalId && !t.deletedAt);
  if (!original) throw new StoreError(404, "NOT_FOUND", "原单不存在");
  if (original.direction !== "EXPENSE") {
    throw new StoreError(422, "VALIDATION_ERROR", "退款原单必须为支出交易");
  }
  income.refundOfTransactionId = original.id;
  income.updatedAt = new Date().toISOString();
  const month = periodOf(income.occurredAt, USER_SETTINGS.billingCycleStartDay);
  evaluateBudget(month);
  return income;
}

export function unlinkRefund(incomeId: string): Transaction {
  const income = getTransaction(incomeId);
  if (income.direction !== "INCOME") {
    throw new StoreError(422, "VALIDATION_ERROR", "只有收入交易可以取消退款关联");
  }
  const month = periodOf(income.occurredAt, USER_SETTINGS.billingCycleStartDay);
  income.refundOfTransactionId = null;
  income.updatedAt = new Date().toISOString();
  evaluateBudget(month);
  return income;
}

/* ------------------------------------------------------------------ 收件箱 */

/** 对齐后端 GET /transactions/inbox：支持分页，返回 Page<Transaction> */
export function listInbox(
  page = 1,
  pageSize = 100,
): Page<Transaction> {
  const all = DB.filter(
    // 转账没有消费分类，不进收件箱
    (tx) => tx.categoryId === null && tx.direction !== "TRANSFER" && !tx.deletedAt,
  ).sort((a, b) => b.occurredAt.localeCompare(a.occurredAt));

  const total = all.length;
  const start = (Math.max(1, page) - 1) * Math.max(1, pageSize);
  const items = all.slice(start, start + Math.max(1, pageSize));

  return { items, page, pageSize, total };
}

export function batchClassify(input: BatchClassifyInput): BatchClassifyResult {
  const category = assertCategory(input.categoryId);
  if (!category.isActive) {
    throw new StoreError(422, "VALIDATION_ERROR", `分类「${category.name}」已停用，不能用于新的归类`);
  }
  if (!Array.isArray(input.ids) || input.ids.length === 0)
    throw new StoreError(422, "VALIDATION_ERROR", "ids 不能为空");

  let updated = 0;
  for (const id of input.ids) {
    const tx = DB.find((item) => item.id === id && !item.deletedAt);
    if (!tx) continue;
    tx.categoryId = category.id;
    tx.status = "classified";
    tx.updatedAt = new Date().toISOString();
    updated += 1;
  }

  let rule: CategoryRule | null = null;
  const keyword = input.createRule?.keyword.trim();
  if (keyword) {
    const existing = RULES.find((item) => item.keyword.toLowerCase() === keyword.toLowerCase());
    if (existing) {
      existing.categoryId = category.id;
      existing.source = "USER";
      rule = { ...existing };
    } else {
      rule = createRule({ keyword, categoryId: category.id });
    }
  }

  return { updated, rule };
}

/** 分类建议：用户规则优先于内置词库 */
export function suggestFor(merchant: string): RuleTestResult {
  return testRule(merchant);
}

/* ------------------------------------------------------------------ 账单导入（CSV） */

const IMPORTS: ImportRecord[] = [];

function hasExternal(source: ImportSource, externalId: string | null | undefined): boolean {
  if (!externalId) return false;
  return DB.some((tx) => !tx.deletedAt && tx.source === source && tx.externalId === externalId);
}

/** 退款自动关联：金额相同、7 天内、商户名含「退款」的收入行（§F-P0-03） */
function linkRefunds(created: Transaction[]) {
  for (const tx of created) {
    if (tx.direction !== "INCOME" || !tx.merchant.includes("退款")) continue;
    const target = DB.find(
      (other) =>
        other.id !== tx.id &&
        other.direction === "EXPENSE" &&
        other.amount === tx.amount &&
        !other.refundOfTransactionId &&
        !other.deletedAt &&
        // 已被其他退款关联过的原始交易不再重复关联
        !DB.some((refund) => refund.refundOfTransactionId === other.id && !refund.deletedAt) &&
        Math.abs(Date.parse(other.occurredAt) - Date.parse(tx.occurredAt)) <= 7 * 24 * 60 * 60 * 1000,
    );
    if (target) tx.refundOfTransactionId = target.id;
  }
}

/** 单阶段导入：解析 → 去重 → 入库，返回 ImportReport（对齐后端 POST /imports/csv 契约） */
export function processCsvImport(
  fileName: string,
  source: ImportSource,
  preview: CsvPreview,
): ImportReport {
  if (!fileName) throw new StoreError(422, "VALIDATION_ERROR", "缺少文件名");
  if (source !== "ALIPAY" && source !== "WECHAT") {
    throw new StoreError(422, "VALIDATION_ERROR", "来源必须是 ALIPAY 或 WECHAT");
  }

  const startTime = Date.now();
  const base = Date.now();
  const created: Transaction[] = [];
  /** 本文件内已出现过的单号（对齐后端 seen 集合） */
  const seen = new Set<string>();
  let duplicated = 0;

  for (const row of preview.rows) {
    if (row.status === "failed") continue;
    if (!row.externalId) continue;
    if (!row.occurredAt || row.amount === null || !row.direction) continue;

    // 幂等去重：库内已存在 或 本文件内重复 → 计入 duplicated，不写库
    if (hasExternal(source, row.externalId) || seen.has(row.externalId)) {
      duplicated += 1;
      continue;
    }
    seen.add(row.externalId);

    // 与后端一致：TRANSFER 不参与自动分类
    const suggestion = row.direction === "TRANSFER" ? null : testRule(row.merchant);
    const categoryId = suggestion?.categoryId ?? null;

    const tx: Transaction = {
      id: `i${base}-${created.length}`,
      occurredAt: row.occurredAt,
      merchant: row.merchant,
      categoryId,
      source,
      amount: row.amount,
      direction: row.direction,
      status: categoryId ? "classified" : "uncategorized",
      note: row.note ?? undefined,
      externalId: row.externalId,
      refundOfTransactionId: null,
      deletedAt: null,
      updatedAt: null,
    };
    DB.push(tx);
    created.push(tx);
  }

  linkRefunds(created);

  const failures: ImportFailure[] = preview.rows
    .filter((row) => row.status === "failed")
    .map((row) => ({ rowNumber: row.rowNumber, reason: row.reason ?? "未知错误", raw: null }));

  const record: ImportRecord = {
    importId: `imp${base}`,
    fileName,
    source,
    created: created.length,
    duplicated,
    failed: failures.length,
    createdAt: new Date().toISOString(),
  };
  IMPORTS.unshift(record);

  return {
    importId: record.importId,
    // 后端 recognized = 成功候选 + 重复行（即所有未被拒识的数据行）
    recognized: created.length + duplicated,
    skippedHeaderRows: preview.skippedHeaderRows,
    duplicated,
    failed: record.failed,
    created: record.created,
    failures,
    durationMs: Date.now() - startTime,
  };
}

/** 对齐后端 GET /imports：返回 Page 对象（items 用后端字段名 id/filename 等） */
export function listImportsPage(
  page: number,
  pageSize: number,
): { items: Array<{ id: string; filename: string; source: ImportSource; created: number; duplicated: number; failed: number; createdAt: string }>; page: number; pageSize: number; total: number } {
  const total = IMPORTS.length;
  const start = (page - 1) * pageSize;
  return {
    items: IMPORTS.slice(start, start + pageSize).map((item) => ({
      id: item.importId,
      filename: item.fileName,
      source: item.source,
      created: item.created,
      duplicated: item.duplicated,
      failed: item.failed,
      createdAt: item.createdAt,
    })),
    page,
    pageSize,
    total,
  };
}

/* ------------------------------------------------------------------ P1 物品档案 */

/**
 * 物品档案的「表」：只存基础字段，日均成本与已穿天数在读取时按当天现算，
 * 口径与真实后端一致（`dailyCost = price / max(1, daysSince)`）。
 */
type WardrobeRecord = Omit<WardrobeItem, "dailyCost" | "daysSince">;

/** 开发桩的图片存储：进程内保存，重启即清空（与其余内存数据一致） */
const WARDROBE_IMAGES = new Map<string, { data: ArrayBuffer; contentType: string }>();
const MAX_IMAGE_BYTES = 5 * 1024 * 1024;

function detectImageExtension(bytes: Uint8Array): { ext: string; contentType: string } | null {
  const startsWith = (prefix: number[]) => prefix.every((byte, index) => bytes[index] === byte);
  if (startsWith([0xff, 0xd8, 0xff])) return { ext: "jpg", contentType: "image/jpeg" };
  if (startsWith([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]))
    return { ext: "png", contentType: "image/png" };
  if (
    startsWith([0x52, 0x49, 0x46, 0x46]) &&
    bytes[8] === 0x57 &&
    bytes[9] === 0x45 &&
    bytes[10] === 0x42 &&
    bytes[11] === 0x50
  ) {
    return { ext: "webp", contentType: "image/webp" };
  }
  return null;
}

/** 上传衣橱图片（对齐 BE-04 / §5.2）：按文件头判类型，按内容哈希去重 */
export function saveWardrobeImage(data: ArrayBuffer): { imageUrl: string; imageHash: string } {
  const bytes = new Uint8Array(data);
  if (bytes.length === 0) {
    throw new StoreError(422, "VALIDATION_ERROR", "图片文件为空，请重新选择", [
      { field: "file", reason: "图片文件为空，请重新选择" },
    ]);
  }
  const detected = detectImageExtension(bytes);
  if (!detected) {
    throw new StoreError(422, "VALIDATION_ERROR", "只支持 jpg / png / webp 图片", [
      { field: "file", reason: "只支持 jpg / png / webp 图片" },
    ]);
  }
  if (bytes.length > MAX_IMAGE_BYTES) {
    throw new StoreError(422, "VALIDATION_ERROR", "图片不能超过 5MB", [
      { field: "file", reason: "图片不能超过 5MB" },
    ]);
  }

  const imageHash = createHash("sha256").update(Buffer.from(data)).digest("hex");
  const fileName = `${imageHash.slice(0, 16)}.${detected.ext}`;
  if (!WARDROBE_IMAGES.has(fileName)) {
    WARDROBE_IMAGES.set(fileName, { data, contentType: detected.contentType });
  }
  return {
    imageUrl: `/api/dev/wardrobe-items/image/${fileName}`,
    imageHash,
  };
}

export function getWardrobeImage(
  fileName: string,
): { data: ArrayBuffer; contentType: string } | null {
  return WARDROBE_IMAGES.get(fileName) ?? null;
}

const WARDROBE: WardrobeRecord[] = [
  {
    id: "w1",
    name: "羊绒大衣",
    price: 129900,
    purchasedAt: "2026-10-12T00:00:00+08:00",
    firstWornAt: "2026-10-20T00:00:00+08:00",
    categoryId: "shopping",
    imageHash: "3f2a9c1d7b6e4f8091a2b3c4d5e6f70819a2b3c4d5e6f70819a2b3c4d5e6f708",
    imageUrl: null,
    deletedAt: null,
  },
  {
    id: "w2",
    name: "跑鞋",
    price: 69900,
    purchasedAt: "2026-08-03T00:00:00+08:00",
    firstWornAt: "2026-08-05T00:00:00+08:00",
    categoryId: "shopping",
    imageHash: null,
    imageUrl: null,
    deletedAt: null,
  },
  {
    id: "w3",
    name: "通勤帆布包",
    price: 23800,
    purchasedAt: "2026-11-02T00:00:00+08:00",
    firstWornAt: null,
    categoryId: "shopping",
    imageHash: null,
    imageUrl: null,
    deletedAt: null,
  },
  {
    // 与示例意图「降噪耳机」相似，用于演示第 17 天的匹配列表
    id: "w4",
    name: "无线降噪耳机",
    price: 99900,
    purchasedAt: "2026-09-01T00:00:00+08:00",
    firstWornAt: "2026-09-03T00:00:00+08:00",
    categoryId: "shopping",
    imageHash: null,
    imageUrl: null,
    deletedAt: null,
  },
];

let wardrobeSequence = 100;

function wardrobeView(record: WardrobeRecord, today: string): WardrobeItem {
  const days = daysSince(record.firstWornAt, today);
  return { ...record, daysSince: days, dailyCost: dailyCostCents(record.price, days) };
}

function wardrobeCategoryName(categoryId: string | null): string {
  return categoryId ? (categoryOf(categoryId)?.name ?? "") : "";
}

const WARDROBE_SORT_FIELDS = new Set(["purchasedAt", "dailyCost", "category"]);

function parseWardrobeSort(raw: string | undefined): { field: string; descending: boolean } {
  const value = (raw ?? "").trim() || "-purchasedAt";
  const descending = value.startsWith("-");
  const field = descending ? value.slice(1) : value;
  if (!WARDROBE_SORT_FIELDS.has(field)) {
    throw new StoreError(422, "VALIDATION_ERROR", `不支持的排序字段：${field}`);
  }
  return { field, descending };
}

/** 对齐后端 GET /wardrobe-items：sort=purchasedAt|dailyCost|category，q，page */
export function listWardrobeItems(query: WardrobeQuery = {}): Page<WardrobeItem> {
  const today = todayISO();
  const { field, descending } = parseWardrobeSort(query.sort);
  const keyword = (query.q ?? "").trim().toLowerCase();

  let records = WARDROBE.filter((item) => !item.deletedAt);
  if (keyword) {
    records = records.filter((item) => item.name.toLowerCase().includes(keyword));
  }

  const views = records.map((item) => wardrobeView(item, today));
  views.sort((left, right) => {
    let delta = 0;
    if (field === "dailyCost") {
      delta = left.dailyCost - right.dailyCost;
    } else if (field === "category") {
      // 未分类排最后，其余按分类名
      const leftName = wardrobeCategoryName(left.categoryId);
      const rightName = wardrobeCategoryName(right.categoryId);
      if (!left.categoryId && right.categoryId) return 1;
      if (left.categoryId && !right.categoryId) return -1;
      delta = leftName.localeCompare(rightName, "zh-Hans-CN");
    } else {
      delta = Date.parse(left.purchasedAt) - Date.parse(right.purchasedAt);
    }
    if (delta === 0) return right.id.localeCompare(left.id);
    return descending ? -delta : delta;
  });

  const page = Math.max(1, query.page ?? 1);
  const pageSize = Math.min(Math.max(query.pageSize ?? 20, 1), 100);
  const start = (page - 1) * pageSize;

  return {
    items: views.slice(start, start + pageSize),
    page,
    pageSize,
    total: views.length,
  };
}

export function getWardrobeItem(id: string): WardrobeItem {
  const record = WARDROBE.find((item) => item.id === id && !item.deletedAt);
  if (!record) throw new StoreError(404, "NOT_FOUND", "物品不存在或已删除");
  return wardrobeView(record, todayISO());
}

function validateWardrobeInput(
  input: Partial<NewWardrobeItemInput>,
  options: { partial?: boolean } = {},
): void {
  const details: Array<{ field: string; reason: string }> = [];
  const partial = options.partial === true;

  if (!partial || input.name !== undefined) {
    const name = (input.name ?? "").trim();
    if (!name) details.push({ field: "name", reason: "物品名称不能为空" });
    else if (name.length > 255) details.push({ field: "name", reason: "物品名称不能超过 255 字" });
  }

  if (!partial || input.price !== undefined) {
    const price = input.price;
    if (typeof price !== "number" || !Number.isInteger(price)) {
      details.push({ field: "price", reason: "价格必须是整数「分」" });
    } else if (price < 0) {
      details.push({ field: "price", reason: "价格不能为负数" });
    }
  }

  if (!partial || input.purchasedAt !== undefined) {
    if (typeof input.purchasedAt !== "string" || !ISO_WITH_TZ.test(input.purchasedAt)) {
      details.push({ field: "purchasedAt", reason: "需为带时区的 ISO 8601 时间" });
    }
  }

  if (input.firstWornAt !== undefined && input.firstWornAt !== null) {
    if (typeof input.firstWornAt !== "string" || !ISO_WITH_TZ.test(input.firstWornAt)) {
      details.push({ field: "firstWornAt", reason: "需为带时区的 ISO 8601 时间" });
    } else if (
      typeof input.purchasedAt === "string" &&
      ISO_WITH_TZ.test(input.purchasedAt) &&
      !firstWornIsValid(input.purchasedAt, input.firstWornAt)
    ) {
      details.push({ field: "firstWornAt", reason: "首次穿着日期不能早于购入日期" });
    }
  }

  if (input.categoryId !== undefined && input.categoryId !== null) {
    if (!CATEGORIES.some((item) => item.id === input.categoryId)) {
      details.push({ field: "categoryId", reason: "分类不存在" });
    }
  }

  if (typeof input.imageHash === "string" && input.imageHash.length > 128) {
    details.push({ field: "imageHash", reason: "图片哈希不能超过 128 字符" });
  }

  if (input.imageUrl !== undefined && input.imageUrl !== null) {
    const url = input.imageUrl.trim();
    if (url.length > 1024) {
      details.push({ field: "imageUrl", reason: "图片地址不能超过 1024 字符" });
    } else if (url !== "" && !url.startsWith("/uploads/") && !url.startsWith("https://")) {
      details.push({ field: "imageUrl", reason: "图片地址仅支持站内 /uploads/ 路径或 https:// 链接" });
    }
  }

  if (details.length > 0) {
    throw new StoreError(422, "VALIDATION_ERROR", "字段校验失败", details);
  }
}

/** 对齐后端 POST /wardrobe-items：图片按哈希去重，同哈希时复用已有存储（不报错） */
export function createWardrobeItem(input: NewWardrobeItemInput): WardrobeItem {
  validateWardrobeInput(input);
  wardrobeSequence += 1;
  const record: WardrobeRecord = {
    id: `w${wardrobeSequence}`,
    name: input.name.trim(),
    price: input.price,
    purchasedAt: input.purchasedAt,
    firstWornAt: input.firstWornAt ?? null,
    categoryId: input.categoryId ?? null,
    imageHash: input.imageHash ?? null,
    imageUrl: input.imageUrl?.trim() || null,
    deletedAt: null,
  };
  WARDROBE.unshift(record);
  return wardrobeView(record, todayISO());
}

/** 对齐后端 PATCH /wardrobe-items/{id}：图片变更需重新哈希 */
export function updateWardrobeItem(
  id: string,
  patch: Partial<NewWardrobeItemInput> & { clearFirstWorn?: boolean; clearCategory?: boolean },
): WardrobeItem {
  const record = WARDROBE.find((item) => item.id === id && !item.deletedAt);
  if (!record) throw new StoreError(404, "NOT_FOUND", "物品不存在或已删除");

  validateWardrobeInput(
    {
      ...patch,
      purchasedAt: patch.purchasedAt ?? record.purchasedAt,
      firstWornAt: patch.clearFirstWorn ? null : (patch.firstWornAt ?? record.firstWornAt),
    },
    { partial: true },
  );

  if (patch.name !== undefined) record.name = patch.name.trim();
  if (patch.price !== undefined) record.price = patch.price;
  if (patch.purchasedAt !== undefined) record.purchasedAt = patch.purchasedAt;
  if (patch.clearFirstWorn) record.firstWornAt = null;
  else if (patch.firstWornAt !== undefined) record.firstWornAt = patch.firstWornAt;
  if (patch.clearCategory) record.categoryId = null;
  else if (patch.categoryId !== undefined) record.categoryId = patch.categoryId;
  if (patch.imageHash !== undefined) record.imageHash = patch.imageHash;
  if (patch.imageUrl !== undefined) record.imageUrl = patch.imageUrl?.trim() || null;

  return wardrobeView(record, todayISO());
}

/** 对齐后端 DELETE /wardrobe-items/{id}：软删除，只写 deletedAt */
export function softDeleteWardrobeItem(id: string): void {
  const record = WARDROBE.find((item) => item.id === id && !item.deletedAt);
  if (!record) throw new StoreError(404, "NOT_FOUND", "物品不存在或已删除");
  record.deletedAt = new Date().toISOString();
}

/* ------------------------------------------------------------------ 设置 */

/** 对齐后端 GET/PATCH /settings：模块开关决定 P1/P2 入口是否显示 */
const USER_SETTINGS: UserSettings = {
  hourlyRate: null,
  persona: "RATIONAL",
  modules: { wardrobe: true, intents: true, feedback: true },
  billingCycleStartDay: 1,
};

export function getSettings(): UserSettings {
  return { ...USER_SETTINGS, modules: { ...USER_SETTINGS.modules } };
}

export function saveSettings(patch: Partial<UserSettings>): UserSettings {
  if (patch.hourlyRate !== undefined) {
    if (patch.hourlyRate !== null && (!Number.isInteger(patch.hourlyRate) || patch.hourlyRate < 0)) {
      throw new StoreError(422, "VALIDATION_ERROR", "时薪需为非负整数「分」");
    }
    USER_SETTINGS.hourlyRate = patch.hourlyRate;
  }
  if (patch.persona) USER_SETTINGS.persona = patch.persona;
  if (patch.modules) {
    USER_SETTINGS.modules = { ...USER_SETTINGS.modules, ...patch.modules };
  }
  if (patch.billingCycleStartDay !== undefined) {
    const day = Number(patch.billingCycleStartDay);
    if (!Number.isInteger(day) || day < 1 || day > 28) {
      throw new StoreError(422, "VALIDATION_ERROR", "账单起始日需在 1–28 之间", [
        { field: "billingCycleStartDay", reason: "取值需在 1–28 之间" },
      ]);
    }
    USER_SETTINGS.billingCycleStartDay = day;
  }
  return getSettings();
}

/** 图片哈希是否已被其他物品占用（建档页「复用已有存储」提示用） */
export function findWardrobeItemByImageHash(imageHash: string): WardrobeItem | null {
  const record = WARDROBE.find((item) => !item.deletedAt && item.imageHash === imageHash);
  return record ? wardrobeView(record, todayISO()) : null;
}

/* ------------------------------------------------------------ P2 购买意图 */

const HOUR_MS = 3_600_000;
const COOLING_HOURS = 48;

/**
 * 意图的「表」：种子用相对当前时间的偏移，保证隔天打开仍有冷静中/待决策/已决策三种状态可看。
 */
const INTENT_BASE = Date.now();
const INTENTS: Array<Omit<PurchaseIntent, "remainingSeconds" | "expired">> = [
  {
    id: "p1",
    itemName: "降噪耳机",
    price: 189900,
    imageUrl: null,
    link: null,
    reason: "通勤太吵，想买个头戴式",
    status: "COOLING_DOWN",
    coolingEndsAt: new Date(INTENT_BASE + 20 * HOUR_MS).toISOString(),
    decision: null,
    deferredOnce: false,
    createdAt: new Date(INTENT_BASE - 28 * HOUR_MS).toISOString(),
  },
  {
    id: "p2",
    itemName: "机械键盘",
    price: 79900,
    imageUrl: null,
    link: null,
    reason: "其实家里已经有一把",
    status: "COOLING_DOWN",
    coolingEndsAt: new Date(INTENT_BASE - 3 * HOUR_MS).toISOString(),
    decision: null,
    deferredOnce: false,
    createdAt: new Date(INTENT_BASE - 51 * HOUR_MS).toISOString(),
  },
  {
    id: "p3",
    itemName: "第四件冲锋衣",
    price: 159900,
    imageUrl: null,
    link: null,
    reason: "已经有了三件",
    status: "DECIDED",
    coolingEndsAt: new Date(INTENT_BASE - 72 * HOUR_MS).toISOString(),
    decision: "ABANDONED",
    deferredOnce: false,
    createdAt: new Date(INTENT_BASE - 120 * HOUR_MS).toISOString(),
  },
  {
    id: "p4",
    itemName: "桌面音箱",
    price: 99900,
    imageUrl: null,
    link: null,
    reason: "先记下来冷静一下",
    status: "CREATED",
    coolingEndsAt: null,
    decision: null,
    deferredOnce: false,
    createdAt: new Date(INTENT_BASE - 2 * HOUR_MS).toISOString(),
  },
];

let intentSequence = 100;

function intentView(intent: Omit<PurchaseIntent, "remainingSeconds" | "expired">): PurchaseIntent {
  let remainingSeconds = 0;
  let expired = false;
  if (intent.status === "COOLING_DOWN" && intent.coolingEndsAt) {
    remainingSeconds = Math.max(
      0,
      Math.floor((Date.parse(intent.coolingEndsAt) - Date.now()) / 1000),
    );
    expired = remainingSeconds <= 0;
  }
  return { ...intent, remainingSeconds, expired };
}

/** 对齐后端 GET /purchase-intents：status 过滤 + 分页，按创建时间倒序 */
export function listPurchaseIntents(query: IntentQuery = {}): Page<PurchaseIntent> {
  let records = [...INTENTS];
  if (query.status) records = records.filter((item) => item.status === query.status);
  records.sort((left, right) => Date.parse(right.createdAt ?? "") - Date.parse(left.createdAt ?? ""));

  const page = Math.max(1, query.page ?? 1);
  const pageSize = Math.min(Math.max(query.pageSize ?? 20, 1), 100);
  const start = (page - 1) * pageSize;

  return {
    items: records.slice(start, start + pageSize).map(intentView),
    page,
    pageSize,
    total: records.length,
  };
}

export function getPurchaseIntent(id: string): PurchaseIntent {
  const record = INTENTS.find((item) => item.id === id);
  if (!record) throw new StoreError(404, "NOT_FOUND", "购买意图不存在");
  return intentView(record);
}

/** 对齐后端 POST /purchase-intents：初始 CREATED */
export function createPurchaseIntent(input: NewPurchaseIntentInput): PurchaseIntent {
  const details: Array<{ field: string; reason: string }> = [];
  const name = (input.itemName ?? "").trim();
  if (!name) details.push({ field: "itemName", reason: "物品名称不能为空" });
  else if (name.length > 255) details.push({ field: "itemName", reason: "物品名称不能超过 255 字" });

  if (typeof input.price !== "number" || !Number.isInteger(input.price)) {
    details.push({ field: "price", reason: "价格必须是整数「分」" });
  } else if (input.price <= 0) {
    details.push({ field: "price", reason: "价格必须大于 0" });
  }

  if (input.reason && input.reason.length > 2000) {
    details.push({ field: "reason", reason: "理由不能超过 2000 字" });
  }
  if (details.length > 0) {
    throw new StoreError(422, "VALIDATION_ERROR", "字段校验失败", details);
  }

  intentSequence += 1;
  const record: Omit<PurchaseIntent, "remainingSeconds" | "expired"> = {
    id: `p${intentSequence}`,
    itemName: name,
    price: input.price,
    imageUrl: input.imageUrl?.trim() || null,
    link: input.link?.trim() || null,
    reason: input.reason?.trim() || null,
    status: "CREATED",
    coolingEndsAt: null,
    decision: null,
    deferredOnce: false,
    createdAt: new Date().toISOString(),
  };
  INTENTS.unshift(record);
  return intentView(record);
}

/** CREATED → COOLING_DOWN：48 小时冷静期；非法流转返回 409（§7.3） */
export function startIntentCooling(id: string): PurchaseIntent {
  const record = INTENTS.find((item) => item.id === id);
  if (!record) throw new StoreError(404, "NOT_FOUND", "购买意图不存在");
  if (record.status !== "CREATED") {
    throw new StoreError(409, "INVALID_STATE_TRANSITION", "该意图已进入冷静期或已决策");
  }
  record.status = "COOLING_DOWN";
  record.coolingEndsAt = new Date(Date.now() + COOLING_HOURS * HOUR_MS).toISOString();
  return intentView(record);
}

/** 延期 48 小时：仅冷静期中、且只能用一次（与后端 defer 同规则） */
export function deferIntent(id: string): PurchaseIntent {
  const record = INTENTS.find((item) => item.id === id);
  if (!record) throw new StoreError(404, "NOT_FOUND", "购买意图不存在");
  if (record.status !== "COOLING_DOWN") {
    throw new StoreError(409, "INVALID_STATE_TRANSITION", "只有冷静期中的意图可以延期");
  }
  if (record.deferredOnce) {
    throw new StoreError(409, "INVALID_STATE_TRANSITION", "延期仅可使用一次");
  }
  const base = Math.max(Date.now(), Date.parse(record.coolingEndsAt ?? "") || 0);
  record.coolingEndsAt = new Date(base + COOLING_HOURS * HOUR_MS).toISOString();
  record.deferredOnce = true;
  return intentView(record);
}

/** 决策：买下 / 放弃会把状态置为 DECIDED；DEFERRED 等价于延期（一次性） */
export function decideIntent(
  id: string,
  decision: "BOUGHT" | "ABANDONED" | "DEFERRED",
): PurchaseIntent {
  const record = INTENTS.find((item) => item.id === id);
  if (!record) throw new StoreError(404, "NOT_FOUND", "购买意图不存在");
  if (record.status === "DECIDED") {
    throw new StoreError(409, "INVALID_STATE_TRANSITION", "该意图已完成决策");
  }
  if (record.status !== "COOLING_DOWN") {
    throw new StoreError(409, "INVALID_STATE_TRANSITION", "意图尚未进入冷静期，不能直接决策");
  }
  if (decision === "DEFERRED") return deferIntent(id);

  record.decision = decision;
  record.status = "DECIDED";
  return intentView(record);
}

/**
 * 相似物品：与后端 `_score_item` 同口径——名称二元组 Jaccard × 0.8 + 价格接近度 × 0.2，
 * 低于 0.3 视为不相似；日均成本按「购入价 ÷ 购入至今的天数」计算。
 */
export function findSimilarItems(intentId: string): SimilarMatch[] {
  const intent = INTENTS.find((item) => item.id === intentId);
  if (!intent) throw new StoreError(404, "NOT_FOUND", "购买意图不存在");

  const today = todayISO();
  return WARDROBE.filter((item) => !item.deletedAt)
    .map((item) => {
      const days = Math.max(1, dateDiffDays(today, item.purchasedAt.slice(0, 10)));
      return {
        itemId: item.id,
        name: item.name,
        similarity: similarityScore(intent.itemName, intent.price, item.name, item.price),
        dailyCost: dailyCostCents(item.price, days),
        purchasedAt: item.purchasedAt,
        categoryId: item.categoryId,
      };
    })
    .filter((match) => match.similarity >= 0.3)
    .sort((left, right) => right.similarity - left.similarity)
    .slice(0, 10);
}

/** 模板文案与后端 `_TEMPLATE` 一致；开发桩没有 AI，统一标记 degraded */
const PERSUASION_TEMPLATE: Record<Persona, string> = {
  RATIONAL:
    "这件「{name}」标价 {price} 元，约占你 {hours} 小时的可支配时间。冷静 48 小时后再决定，往往能过滤掉大部分冲动。",
  GENTLE:
    "看到「{name}」心动很正常。它值 {price} 元，先放一放，等 48 小时冷静期结束，再问问自己是不是仍然需要它。",
  DIRECT: "「{name}」{price} 元，等于 {hours} 小时工作。别急着下单，48 小时后还想要再买。",
};

const PERSUASION_NO_HOURS: Partial<Record<Persona, string>> = {
  RATIONAL: "这件「{name}」标价 {price} 元。冷静 48 小时后再决定，往往能过滤掉大部分冲动。",
  DIRECT: "「{name}」{price} 元。别急着下单，48 小时后还想要再买。",
};

/** AI 劝阻：工时按「价格 ÷ 时薪」折算；未设置时薪时返回 null（与后端一致） */
export function generatePersuasion(intentId: string, persona: Persona): Persuasion {
  const intent = INTENTS.find((item) => item.id === intentId);
  if (!intent) throw new StoreError(404, "NOT_FOUND", "购买意图不存在");

  const rate = USER_SETTINGS.hourlyRate;
  const workHours =
    rate && rate > 0 ? Math.round((intent.price / rate) * 10) / 10 : null;

  let template = PERSUASION_TEMPLATE[persona] ?? PERSUASION_TEMPLATE.RATIONAL;
  const fields: Record<string, string> = {
    name: intent.itemName,
    price: (intent.price / 100).toFixed(2),
  };
  if (workHours === null) {
    if (template.includes("{hours}")) {
      template = PERSUASION_NO_HOURS[persona] ?? PERSUASION_NO_HOURS.RATIONAL!;
    }
  } else {
    fields.hours = Number.isInteger(workHours) ? String(workHours) : workHours.toFixed(1);
  }

  return {
    text: template.replace(/\{(\w+)\}/g, (_, key: string) => fields[key] ?? ""),
    persona,
    degraded: true,
    workHours,
  };
}
