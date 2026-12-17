import type {
  AlertEvent,
  ApiErrorBody,
  BackendErrorDetails,
  BatchClassifyInput,
  BatchClassifyResult,
  BatchSoftDeleteResult,
  Budget,
  CategoryRule,
  CategorySlice,
  CategorySuggestion,
  CategoryType,
  CategoryWithCount,
  DevErrorDetails,
  FieldError,
  ImportRecord,
  ImportReport,
  ImportSource,
  IntentQuery,
  Modules,
  MonthSummary,
  NewPurchaseIntentInput,
  NewTransactionInput,
  NewWardrobeItemInput,
  Page,
  Persona,
  Persuasion,
  PurchaseIntent,
  RefundCandidate,
  SimilarMatch,
  Transaction,
  TransactionPatch,
  TrendPoint,
  TxPage,
  TxQuery,
  UserSettings,
  WardrobeImageUpload,
  WardrobeItem,
  WardrobeQuery,
} from "@/lib/api/types";
// 显式相对路径 + .ts 扩展：Node 原生 test runner 直接跑 TS 时需要（同 lib/wardrobe.ts）
import { resolveAssetPath } from "../asset-url.ts";
import type { ScreenshotCandidate, ScreenshotSubmitResult } from "../screenshot/types.ts";

/**
 * 唯一的 HTTP 出口（对应设计基线 §7.2）。
 * - 配了 NEXT_PUBLIC_API_BASE 就直连 FastAPI；否则落到同仓的开发桩 /api/dev。
 * - 页面只依赖这里的函数，切换后端不改调用方。
 */
const RAW_BASE = (process.env.NEXT_PUBLIC_API_BASE ?? "").trim();
export const API_BASE = RAW_BASE ? RAW_BASE.replace(/\/+$/, "") : "/api/dev";
export const USING_DEV_STUB = RAW_BASE === "";

/** 将后端 FastAPI 或开发桩的 details 统一规范化为 FieldError[] */
function normalizeDetails(raw: ApiErrorBody["details"]): FieldError[] {
  if (!raw) return [];
  // 后端 FastAPI 格式：{ requestId?, errors: [{ loc, type, msg }] }
  if (!Array.isArray(raw)) {
    const backend = raw as BackendErrorDetails;
    return (backend.errors ?? []).map((err) => ({
      field: Array.isArray(err.loc) ? err.loc.map(String).join(".") : String(err.loc ?? ""),
      reason: err.msg,
    }));
  }
  // 开发桩格式：Array<{ field, reason }>
  return raw as DevErrorDetails;
}

export class ApiError extends Error {
  readonly code: string;
  readonly status: number;
  /** 规范化后的逐字段错误列表（两端统一），直接用于组件渲染 */
  readonly fieldErrors: FieldError[];
  /** @deprecated 保留原始 details 向后兼容，新代码请用 fieldErrors */
  readonly details?: Array<{ field: string; reason: string }>;

  constructor(
    message: string,
    code: string,
    status: number,
    rawDetails?: ApiErrorBody["details"],
  ) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
    this.fieldErrors = normalizeDetails(rawDetails);
    // 向后兼容：旧代码访问 details?.[0] 也能工作（如果 dev stub 格式）
    this.details = Array.isArray(rawDetails) ? rawDetails : this.fieldErrors;
  }
}

const REQUEST_TIMEOUT_MS = 8000;

/**
 * 单请求超时覆盖：AI 劝阻的后端超时是 8s 并会降级返回 200，
 * 客户端必须等得比它久，否则会先 Abort 而错过 degraded 模板。
 */
type RequestOptions = { timeoutMs?: number };

async function request<T>(path: string, init?: RequestInit, options?: RequestOptions): Promise<T> {
  const timeoutMs = options?.timeoutMs ?? REQUEST_TIMEOUT_MS;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const isFormData = typeof FormData !== "undefined" && init?.body instanceof FormData;

  try {
    const response = await fetch(`${API_BASE}${path}`, {
      ...init,
      signal: controller.signal,
      cache: "no-store",
      headers: {
        ...(isFormData ? {} : { "Content-Type": "application/json" }),
        ...(init?.headers ?? {}),
      },
    });

    if (!response.ok) {
      const body = (await response.json().catch(() => null)) as ApiErrorBody | null;
      throw new ApiError(
        body?.message ?? `请求失败（HTTP ${response.status}）`,
        body?.code ?? "HTTP_ERROR",
        response.status,
        body?.details,
      );
    }

    if (response.status === 204) return undefined as T;
    return (await response.json()) as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (error instanceof DOMException && error.name === "AbortError") {
      throw new ApiError(`请求超时（${Math.round(timeoutMs / 1000)}s），请稍后重试`, "TIMEOUT", 0);
    }
    throw new ApiError("网络异常，请确认后端已启动", "NETWORK_ERROR", 0);
  } finally {
    clearTimeout(timer);
  }
}

export function listTransactions(query: TxQuery): Promise<TxPage> {
  const params = new URLSearchParams({
    page: String(query.page),
    pageSize: String(query.pageSize),
    source: query.source,
    categoryId: query.categoryId,
  });
  if (query.month) params.set("month", query.month);
  if (query.direction && query.direction !== "ALL") params.set("direction", query.direction);
  if (query.keyword.trim()) params.set("q", query.keyword.trim());

  return request<TxPage>(`/transactions?${params.toString()}`);
}

export function getMonthSummary(month: string): Promise<MonthSummary> {
  const params = new URLSearchParams();
  if (month) params.set("month", month);
  return request<MonthSummary>(`/stats/summary?${params.toString()}`);
}

/** GET /stats/monthly：month 为截止月份（对齐后端 month 参数，不使用 endPeriod） */
export function getMonthlyTrend(month: string, months = 6): Promise<TrendPoint[]> {
  const params = new URLSearchParams({ months: String(months) });
  if (month) params.set("month", month);
  return request<TrendPoint[]>(`/stats/monthly?${params.toString()}`);
}

export function getCategoryBreakdown(month: string): Promise<CategorySlice[]> {
  const params = new URLSearchParams();
  if (month) params.set("month", month);
  return request<CategorySlice[]>(`/stats/categories?${params.toString()}`);
}

/* ------------------------------------------------------------ 账单导入（CSV） */

/** 真实后端契约：上传即解析入库，一次调用返回导入报告 */
export function importCsv(file: File, source?: ImportSource): Promise<ImportReport> {
  const form = new FormData();
  form.append("file", file);
  if (source) form.append("source", source);
  return request<ImportReport>("/imports/csv", { method: "POST", body: form });
}

type ImportRecordRaw = {
  id: string;
  filename: string;
  source: ImportSource;
  created: number;
  duplicated: number;
  failed: number;
  createdAt: string;
};

type ImportPageRaw = {
  items: ImportRecordRaw[];
  page: number;
  pageSize: number;
  total: number;
};

/** 对齐后端 GET /imports：返回分页对象 Page<ImportRecord>，组件取 page.items */
export async function listImports(
  pageNum = 1,
  pageSize = 20,
): Promise<Page<ImportRecord>> {
  const raw = await request<ImportPageRaw>(
    `/imports?page=${pageNum}&pageSize=${pageSize}`,
  );
  const items: ImportRecord[] = (raw.items ?? []).map((item) => ({
    importId: item.id,
    fileName: item.filename,
    source: item.source,
    created: item.created,
    duplicated: item.duplicated,
    failed: item.failed,
    createdAt: item.createdAt,
  }));
  return {
    items,
    page: raw.page ?? pageNum,
    pageSize: raw.pageSize ?? pageSize,
    total: raw.total ?? items.length,
  };
}

/* -------------------------------------------------------------- 预算与预警 */

/**
 * 读取预算：不传 month 时后端按服务端当前月返回；任意月份未设置时都返回
 * `{amount: null, configured: false}`，前端据此展示「未设置」引导，不会拿到占位预算。
 */
export function getBudget(month?: string): Promise<Budget> {
  const query = month ? `?month=${encodeURIComponent(month)}` : "";
  return request<Budget>(`/budget${query}`);
}

/** 保存预算：month 必传（取自 GET 返回的 month），避免跨月后写到错误的账期 */
export function saveBudget(input: Partial<Budget>): Promise<Budget> {
  return request<Budget>("/budget", { method: "PUT", body: JSON.stringify(input) });
}

export function listAlerts(
  query: { month?: string; page?: number; pageSize?: number; includeRevoked?: boolean } = {},
): Promise<
  Page<AlertEvent>
> {
  const params = new URLSearchParams({
    page: String(query.page ?? 1),
    pageSize: String(query.pageSize ?? 20),
  });
  if (query.month) params.set("month", query.month);
  if (query.includeRevoked) params.set("includeRevoked", "true");
  return request<Page<AlertEvent>>(`/alerts?${params.toString()}`);
}

export function getRefundCandidates(transactionId: string): Promise<RefundCandidate[]> {
  return request<RefundCandidate[]>(`/transactions/${transactionId}/refund-candidates`);
}

export function linkRefund(transactionId: string, originalId: string): Promise<Transaction> {
  return request<Transaction>(`/transactions/${transactionId}/refund-link`, {
    method: "POST",
    body: JSON.stringify({ originalId: Number(originalId) }),
  });
}

export function unlinkRefund(transactionId: string): Promise<Transaction> {
  return request<Transaction>(`/transactions/${transactionId}/refund-link`, {
    method: "DELETE",
  });
}

export function markAlertRead(id: string): Promise<AlertEvent> {
  return request<AlertEvent>(`/alerts/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ read: true }),
  });
}

export function suggestCategory(merchant: string): Promise<CategorySuggestion> {
  return request<CategorySuggestion>(`/categories/suggest?name=${encodeURIComponent(merchant)}`);
}

export function createTransaction(
  input: NewTransactionInput,
  options?: { idempotencyKey?: string },
): Promise<Transaction> {
  return request<Transaction>("/transactions", {
    method: "POST",
    headers: options?.idempotencyKey ? { "Idempotency-Key": options.idempotencyKey } : undefined,
    body: JSON.stringify(input),
  });
}

export function getTransaction(id: string): Promise<Transaction> {
  return request<Transaction>(`/transactions/${id}`);
}

export function updateTransaction(id: string, patch: TransactionPatch): Promise<Transaction> {
  return request<Transaction>(`/transactions/${id}`, {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
}

/** 软删除：后端只写 deleted_at */
export function deleteTransaction(id: string): Promise<void> {
  return request<void>(`/transactions/${id}`, { method: "DELETE" });
}

/**
 * 批量软删除（BE-03 / §5.1）：一次请求把多条记录移入回收，语义与单条软删除一致。
 * 不物理删除；不存在或已删除的 id 不计入返回的 deleted，前端据此提示跳过条数。
 */
export function batchSoftDelete(ids: string[]): Promise<BatchSoftDeleteResult> {
  return request<BatchSoftDeleteResult>("/transactions/batch-soft-delete", {
    method: "POST",
    body: JSON.stringify({ ids }),
  });
}

/* -------------------------------------------------------------- 分类与规则 */

export function listCategories(type?: CategoryType): Promise<CategoryWithCount[]> {
  const params = new URLSearchParams();
  if (type) params.set("type", type);
  const query = params.toString();
  return request<CategoryWithCount[]>(`/categories${query ? `?${query}` : ""}`);
}

export function createCategory(input: { name: string; type: CategoryType }): Promise<CategoryWithCount> {
  return request<CategoryWithCount>("/categories", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function renameCategory(id: string, name: string): Promise<CategoryWithCount> {
  return request<CategoryWithCount>(`/categories/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ name }),
  });
}

/**
 * 停用 / 启用分类（FE-02，§5.4）：PATCH `/categories/{id}` 提交 `isActive`。
 * 内置分类不可物理删除，只能停用；停用后不再出现在归类选择器，历史记录名称不变。
 */
export function setCategoryActive(id: string, isActive: boolean): Promise<CategoryWithCount> {
  return request<CategoryWithCount>(`/categories/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ isActive }),
  });
}

export function deleteCategory(id: string): Promise<void> {
  return request<void>(`/categories/${id}`, { method: "DELETE" });
}

export function listRules(): Promise<CategoryRule[]> {
  return request<CategoryRule[]>("/category-rules");
}

export function createRule(input: { keyword: string; categoryId: string }): Promise<CategoryRule> {
  return request<CategoryRule>("/category-rules", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function deleteRule(id: string): Promise<void> {
  return request<void>(`/category-rules/${id}`, { method: "DELETE" });
}

/** 启用/停用规则（内置规则也可停用，FE-5）：PATCH /category-rules/{id} 提交 isActive */
export function setRuleActive(id: string, isActive: boolean): Promise<CategoryRule> {
  return request<CategoryRule>(`/category-rules/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ isActive }),
  });
}

/* ------------------------------------------------------------------ 收件箱 */

/** 对齐后端 GET /transactions/inbox：返回分页对象 Page<Transaction> */
export function listInbox(page = 1, pageSize = 100): Promise<Page<Transaction>> {
  const params = new URLSearchParams({
    page: String(page),
    pageSize: String(pageSize),
  });
  return request<Page<Transaction>>(`/transactions/inbox?${params.toString()}`);
}

export function batchClassify(input: BatchClassifyInput): Promise<BatchClassifyResult> {
  return request<BatchClassifyResult>("/transactions/batch-classify", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/** 撤销归类的入参：`categoryId` 为原状态，null 表示原本就在收件箱 */
export type UndoClassifyEntry = { id: string; categoryId: string | null };

/**
 * 撤销归类（FE-01）：按记录的原状态回退。
 * - 原状态为未分类 → PATCH `categoryId=null`（后端显式 null 等价清空分类，记录回到收件箱）；
 * - 原状态有分类 → 复用 batchClassify 归回原分类。
 * 单条失败不影响其他条，返回实际回退数与失败数（按记录计）。
 */
export async function undoClassify(
  entries: UndoClassifyEntry[],
): Promise<{ reverted: number; failed: number }> {
  const clears: string[] = [];
  const groups = new Map<string, string[]>();
  for (const entry of entries) {
    if (!entry.categoryId) {
      clears.push(entry.id);
      continue;
    }
    const bucket = groups.get(entry.categoryId) ?? [];
    bucket.push(entry.id);
    groups.set(entry.categoryId, bucket);
  }

  const jobs: Array<{ count: number; run: () => Promise<number> }> = [
    ...clears.map((id) => ({
      count: 1,
      run: () => updateTransaction(id, { categoryId: null }).then(() => 1),
    })),
    ...[...groups.entries()].map(([categoryId, ids]) => ({
      count: ids.length,
      run: () => batchClassify({ ids, categoryId }).then((result) => result.updated),
    })),
  ];

  const settled = await Promise.allSettled(jobs.map((job) => job.run()));
  let reverted = 0;
  let failed = 0;
  settled.forEach((result, index) => {
    if (result.status === "fulfilled") reverted += result.value;
    else failed += jobs[index].count;
  });
  return { reverted, failed };
}

/* ------------------------------------------------------------ P1 物品档案 */

/**
 * 对齐 §7.2：GET /wardrobe-items
 * 查询参数 `sort`（purchasedAt|dailyCost|category，`-` 前缀降序）、`q`、`page`、`pageSize`。
 * 返回分页对象 Page<WardrobeItem>。
 */
export function listWardrobeItems(query: WardrobeQuery = {}): Promise<Page<WardrobeItem>> {
  const params = new URLSearchParams({
    page: String(query.page ?? 1),
    pageSize: String(query.pageSize ?? 20),
    sort: query.sort ?? "-purchasedAt",
  });
  if (query.q?.trim()) params.set("q", query.q.trim());
  return request<Page<WardrobeItem>>(`/wardrobe-items?${params.toString()}`);
}

/** 对齐 §7.2：POST /wardrobe-items —— 图片地址/哈希均透传服务端上传结果 */
export function createWardrobeItem(input: NewWardrobeItemInput): Promise<WardrobeItem> {
  return request<WardrobeItem>("/wardrobe-items", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/**
 * 上传衣橱图片（BE-04 / §5.2）：multipart/form-data，字段名 `file`。
 * 只接受 jpg / png / webp 且不超过 5MB；返回可访问地址与内容哈希。
 */
export function uploadWardrobeImage(file: File): Promise<WardrobeImageUpload> {
  const form = new FormData();
  form.append("file", file);
  return request<WardrobeImageUpload>("/wardrobe-items/image", {
    method: "POST",
    body: form,
  });
}

export function getWardrobeItem(id: string): Promise<WardrobeItem> {
  return request<WardrobeItem>(`/wardrobe-items/${id}`);
}

/**
 * 图片等静态资源地址：后端返回的是站内路径（如 `/uploads/wardrobe/2026/12/x.png`）。
 * - 同源部署（反向代理）时原样使用；
 * - 直连后端开发时（`NEXT_PUBLIC_API_BASE=http://127.0.0.1:8000/api/v1`）补上后端源，
 *   否则浏览器会去前端端口找 `/uploads` 导致 404。
 */
export function resolveAssetUrl(path: string | null | undefined): string | null {
  return resolveAssetPath(path, USING_DEV_STUB ? "" : RAW_BASE);
}

/** 对齐 §7.2：PATCH /wardrobe-items/{id}（P13 详情页用，P12 暂不调用） */
export function updateWardrobeItem(
  id: string,
  patch: Partial<NewWardrobeItemInput> & {
    clearFirstWorn?: boolean;
    clearCategory?: boolean;
  },
): Promise<WardrobeItem> {
  return request<WardrobeItem>(`/wardrobe-items/${id}`, {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
}

/** 软删除：后端只写 deletedAt（§7.2） */
export function deleteWardrobeItem(id: string): Promise<void> {
  return request<void>(`/wardrobe-items/${id}`, { method: "DELETE" });
}

/* ------------------------------------------------------------------ 设置 */

/** 读取设置：模块开关决定 P1/P2 入口是否显示（§9.2 Q9） */
export function getSettings(): Promise<UserSettings> {
  return request<UserSettings>("/settings");
}

/** 局部更新设置（§7.2）：时薪、默认人设、模块开关均可单独提交 */
export function updateSettings(patch: {
  hourlyRate?: number | null;
  persona?: Persona;
  modules?: Partial<Modules>;
  /** 账单起始日 1–28（BE-06） */
  billingCycleStartDay?: number;
}): Promise<UserSettings> {
  return request<UserSettings>("/settings", {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
}

/* ---------------------------------------------------------- P2 购买意图 */

/** 对齐 §7.2：GET /purchase-intents —— status 过滤，返回 Page<PurchaseIntent> */
export function listPurchaseIntents(query: IntentQuery = {}): Promise<Page<PurchaseIntent>> {
  const params = new URLSearchParams({
    page: String(query.page ?? 1),
    pageSize: String(query.pageSize ?? 20),
  });
  if (query.status) params.set("status", query.status);
  return request<Page<PurchaseIntent>>(`/purchase-intents?${params.toString()}`);
}

/** 对齐 §7.2：POST /purchase-intents，初始状态 CREATED */
export function createPurchaseIntent(input: NewPurchaseIntentInput): Promise<PurchaseIntent> {
  return request<PurchaseIntent>("/purchase-intents", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function getPurchaseIntent(id: string): Promise<PurchaseIntent> {
  return request<PurchaseIntent>(`/purchase-intents/${id}`);
}

/**
 * 进入 48 小时冷静期（CREATED → COOLING_DOWN）。
 * 文档契约表未单列该端点，后端在 `/purchase-intents/{id}/cooling` 补齐了闭环（F10 第 5 步）。
 */
export function startIntentCooling(id: string): Promise<PurchaseIntent> {
  return request<PurchaseIntent>(`/purchase-intents/${id}/cooling`, { method: "POST" });
}

/**
 * 决策（§7.2）：body `{decision}`。
 * 买下 / 放弃会把状态置为 DECIDED；延期等价于调用 defer（一次性）。
 * 非法流转返回 409 INVALID_STATE_TRANSITION。
 */
export function decideIntent(
  id: string,
  decision: "BOUGHT" | "ABANDONED" | "DEFERRED",
): Promise<PurchaseIntent> {
  return request<PurchaseIntent>(`/purchase-intents/${id}/decision`, {
    method: "POST",
    body: JSON.stringify({ decision }),
  });
}

/** 延期 48 小时（§7.2）：仅 COOLING_DOWN 可用，二次延期返回 409 */
export function deferIntent(id: string): Promise<PurchaseIntent> {
  return request<PurchaseIntent>(`/purchase-intents/${id}/defer`, { method: "POST" });
}

/**
 * 相似物品（§7.2）：元数据粗筛 + CLIP 精排。
 * 当前后端用「名称二元组 Jaccard + 价格接近度」打分；返回按相似度降序、最多 10 条。
 */
export function findSimilarItems(id: string): Promise<SimilarMatch[]> {
  return request<SimilarMatch[]>(`/purchase-intents/${id}/similar`, { method: "POST" });
}

/**
 * AI 劝阻（§7.2）：body `{persona}`，后端 8 秒超时后返回 200 + `degraded=true` 的模板文案；
 * 响应直接包含实际采用的 persona，无需前端补字段。客户端超时放宽到 12s，确保能收到降级结果（Q8）。
 * 密钥只在服务端，前端不持有任何 AI 凭证。
 */
export function generatePersuasion(id: string, persona: Persona): Promise<Persuasion> {
  return request<Persuasion>(
    `/purchase-intents/${id}/persuasion`,
    { method: "POST", body: JSON.stringify({ persona }) },
    { timeoutMs: 12_000 },
  );
}

/* ------------------------------------------------------------ 截图识别（本地 OCR） */

/**
 * 提交截图候选：保留的行进入 rows，被用户跳过的编号进入 skippedClientIds。
 * 后端逐行校验、查重并入库，返回创建 / 跳过 / 失败统计。
 */
export function submitScreenshotCandidates(
  candidates: ScreenshotCandidate[],
): Promise<ScreenshotSubmitResult> {
  const rows = candidates
    .filter((candidate) => candidate.keep)
    .map((candidate) => ({
      clientId: candidate.clientId,
      merchant: candidate.merchant,
      amount: candidate.amount,
      direction: candidate.direction,
      occurredAt: candidate.occurredAt,
      note: candidate.note || null,
    }));
  const skippedClientIds = candidates
    .filter((candidate) => !candidate.keep)
    .map((candidate) => candidate.clientId);

  return request<ScreenshotSubmitResult>("/imports/screenshot-candidates", {
    method: "POST",
    body: JSON.stringify({ rows, skippedClientIds }),
  });
}
