/**
 * 开发桩的账单 CSV 解析（仅被 app/api/dev/imports/csv 引用）。
 *
 * ⚠️ 规则逐条对齐后端 `backend/app/domain/services/csv_parser.py`，
 *    目的是让「开发桩 → 真实后端」切换时同一份账单得到同样的 ImportReport
 *    （F-06：0 元行、`/` 中性行的判定必须与后端一致）。
 *
 * 与后端一致的关键点：
 * - 表头识别要求「交易时间 + 金额」两列同时存在；
 * - 分隔线、页脚（导出时间/共 N 笔记录/注：…）属于噪声行，跳过而不算失败；
 * - 金额 0.00 是合法值（不等于解析失败）；
 * - 收/支 为空或 `/` 时按「不计收支 / 转账 / 提现 / 退款」上下文兜底，最后按金额符号兜底。
 *
 * 后端就绪后（NEXT_PUBLIC_API_BASE 指向 FastAPI），本文件不再参与导入链路。
 */
import type { CsvPreview, ImportParsedRow, ImportSource, TxDirection } from "@/lib/api/types";

export class CsvParseError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "CsvParseError";
  }
}

/** 与后端一致：单笔金额上限 10^12 分（100 亿元） */
const MAX_AMOUNT_CENTS = 10 ** 12;

/** 优先按 UTF-8 严格解码；失败说明是 GBK（支付宝导出默认） */
export function decodeCsvBytes(bytes: Uint8Array): string {
  if (bytes.length >= 3 && bytes[0] === 0xef && bytes[1] === 0xbb && bytes[2] === 0xbf) {
    return new TextDecoder("utf-8").decode(bytes.subarray(3));
  }
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    try {
      return new TextDecoder("gbk").decode(bytes);
    } catch {
      return new TextDecoder("utf-8").decode(bytes);
    }
  }
}

/** 支持双引号包裹与字段内逗号（金额常写成 "1,299.00"） */
function splitCsvLine(line: string): string[] {
  const cells: string[] = [];
  let current = "";
  let quoted = false;

  for (let index = 0; index < line.length; index += 1) {
    const char = line[index];
    if (quoted) {
      if (char === '"') {
        if (line[index + 1] === '"') {
          current += '"';
          index += 1;
        } else {
          quoted = false;
        }
      } else {
        current += char;
      }
      continue;
    }
    if (char === '"') {
      quoted = true;
    } else if (char === ",") {
      cells.push(current);
      current = "";
    } else {
      current += char;
    }
  }
  cells.push(current);
  return cells.map((cell) => cell.trim());
}

/** 对齐后端 normalize_header：NFKC + 去 BOM/引号 + 去全部空白 + 小写 */
function normalizeHeader(value: string | null | undefined): string {
  if (!value) return "";
  return value
    .normalize("NFKC")
    .replace(/\uFEFF/g, "")
    .replace(/["']/g, "")
    .replace(/\s+/g, "")
    .toLowerCase();
}

/** 列别名，按优先级排列（与后端 _ALIASES 一致） */
const COLUMN_ALIASES: ReadonlyArray<readonly [ColumnKey, readonly string[]]> = [
  ["occurredAt", ["交易时间", "交易创建时间", "付款时间", "支付时间", "时间"]],
  ["amount", ["金额(元)", "金额", "发生金额", "金额元"]],
  ["merchant", ["交易对方", "商户全称", "对方", "交易对象"]],
  ["note", ["商品", "商品说明", "商品名称", "备注"]],
  ["flow", ["收/支", "收支", "资金流向", "收支类型"]],
  ["externalId", ["交易单号", "交易号", "交易订单号", "订单号"]],
  ["tradeType", ["交易类型", "类型"]],
] as const;

type ColumnKey = "occurredAt" | "amount" | "merchant" | "note" | "flow" | "externalId" | "tradeType";

type ColumnMap = Partial<Record<ColumnKey, number>>;

function matchHeader(cells: string[]): ColumnMap | null {
  const normalized = cells.map((cell) => normalizeHeader(cell));
  const mapping: ColumnMap = {};

  for (const [key, aliases] of COLUMN_ALIASES) {
    for (const alias of aliases) {
      const index = normalized.indexOf(normalizeHeader(alias));
      if (index >= 0) {
        mapping[key] = index;
        break;
      }
    }
  }

  // 后端要求「交易时间 + 金额」同时命中才算表头
  if (mapping.occurredAt !== undefined && mapping.amount !== undefined) return mapping;
  return null;
}

/** 取单元格并规整空白：保留日期与时间之间的单个空格 */
function cell(row: string[], index: number | undefined): string {
  if (index === undefined || index >= row.length) return "";
  return row[index].replace(/\u3000/g, " ").split(/\s+/).filter(Boolean).join(" ");
}

/* -------------------------------------------------------------- 噪声行判定 */

const SEPARATOR_CHARS = new Set(Array.from("-—=_ \u3000\t*"));
const FOOTER_MARKERS = ["导出时间", "共", "笔记录", "注：", "说明：", "以上"];

/** 空行、纯分隔线、页脚说明 → 噪声行（跳过，不计入失败） */
function isNoiseLine(row: string[]): boolean {
  const cells = row.filter((item) => item.trim());
  if (cells.length === 0) return true;
  const joined = cells.join("").trim();
  if (joined && Array.from(joined).every((char) => SEPARATOR_CHARS.has(char))) return true;
  if (cells.length <= 2 && FOOTER_MARKERS.some((marker) => joined.includes(marker))) return true;
  return false;
}

/* ------------------------------------------------------------ 金额 / 时间 */

/** 千分位与小数点写法归一（对齐后端 _normalize_separators） */
function normalizeSeparators(text: string): string {
  const hasDot = text.includes(".");
  const hasComma = text.includes(",");

  if (hasDot && hasComma) {
    // 1.234,56 → 1234.56；1,234.56 → 1234.56
    if (text.lastIndexOf(",") > text.lastIndexOf(".")) {
      return text.replace(/\./g, "").replace(/,/g, ".");
    }
    return text.replace(/,/g, "");
  }
  if (hasComma) {
    const parts = text.split(",");
    // 12,3 → 12.3；12,345 → 12345
    if (parts.length === 2 && parts[1].length >= 1 && parts[1].length <= 2) {
      return `${parts[0]}.${parts[1]}`;
    }
    return text.replace(/,/g, "");
  }
  return text;
}

const CURRENCY_MARKS = ["¥", "￥", "$", "€", "£", "元", "RMB", "CNY", "人民币"];

/**
 * 账单金额 → 有符号整数「分」；无法识别返回 null。
 * 与后端 parse_amount_to_cents 一致：0.00 合法（返回 0），(12.30) 视为负数。
 */
function parseAmountToCents(raw: string): number | null {
  let text = (raw ?? "").normalize("NFKC").replace(/[ \t\r\n\u00a0\u3000]/g, "");
  if (!text) return null;

  let negative = false;
  if (text.startsWith("(") && text.endsWith(")")) {
    negative = true;
    text = text.slice(1, -1);
  }
  for (const mark of CURRENCY_MARKS) {
    text = text.split(mark).join("");
  }
  text = text.replace(/[ \t\r\n\u00a0\u3000]/g, "");
  if (text.startsWith("-")) {
    negative = true;
    text = text.slice(1);
  }
  text = text.replace(/^\+/, "");
  if (!text) return null;

  text = normalizeSeparators(text);
  if (!/^\d+(\.\d+)?$/.test(text)) return null;

  const [integerPart, fractionRaw = ""] = text.split(".");
  let cents = Number(integerPart) * 100 + Number((fractionRaw + "00").slice(0, 2));
  // 第三位起四舍五入（对齐后端 Decimal ROUND_HALF_UP）
  if (fractionRaw.length > 2 && Number(fractionRaw[2]) >= 5) cents += 1;

  const signed = negative ? -cents : cents;
  if (!Number.isFinite(signed) || Math.abs(signed) > MAX_AMOUNT_CENTS) return null;
  return signed;
}

function pad2(value: number): string {
  return String(value).padStart(2, "0");
}

/** 时间 → ISO 8601（+08:00）；与后端 _TIME_FORMATS 覆盖的写法一致 */
function parseOccurredAt(raw: string): string | null {
  const text = (raw ?? "").trim().replace(/\s+/g, " ");
  if (!text) return null;

  const normalized = text
    .replace(/\//g, "-")
    .replace(/年/g, "-")
    .replace(/月/g, "-")
    .replace(/日/g, " ")
    .trim();

  const match = normalized.match(
    /^(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T](\d{1,2}):(\d{1,2})(?::(\d{1,2}))?)?$/,
  );
  if (!match) return null;

  const [, year, month, day, hour = "0", minute = "0", second = "0"] = match;
  const monthNumber = Number(month);
  const dayNumber = Number(day);
  const hourNumber = Number(hour);
  const minuteNumber = Number(minute);
  const secondNumber = Number(second);

  if (monthNumber < 1 || monthNumber > 12) return null;
  if (dayNumber < 1 || dayNumber > 31) return null;
  if (hourNumber > 23 || minuteNumber > 59 || secondNumber > 59) return null;

  return `${year}-${pad2(monthNumber)}-${pad2(dayNumber)}T${pad2(hourNumber)}:${pad2(
    minuteNumber,
  )}:${pad2(secondNumber)}+08:00`;
}

/**
 * 收/支方向判定（对齐后端 _parse_direction）。
 * `收/支` 为 `/`、空或无法识别时：先看交易类型/说明上下文，最后按金额符号兜底 —— 不会判失败。
 */
function parseDirection(
  flowRaw: string,
  signedCents: number,
  tradeType: string,
  note: string,
): TxDirection {
  const text = normalizeHeader(flowRaw);
  const context = normalizeHeader(`${tradeType} ${note}`);

  if (text.includes("不计收支") || context.includes("转账") || context.includes("提现")) {
    return "TRANSFER";
  }
  if (text.includes("收入")) return "INCOME";
  if (text.includes("支出")) return "EXPENSE";
  if (context.includes("退款")) return "INCOME";
  return signedCents >= 0 ? "EXPENSE" : "INCOME";
}

/* ------------------------------------------------------------------ 主流程 */

function detectSource(lines: string[]): ImportSource {
  const head = lines.slice(0, 40).join("\n");
  if (head.includes("支付宝")) return "ALIPAY";
  if (head.includes("微信")) return "WECHAT";
  // 后端默认按支付宝处理
  return "ALIPAY";
}

export function parseBillCsv(text: string, fileName: string, size: number): CsvPreview {
  const lines = text.replace(/\r\n?/g, "\n").split("\n");
  const rows = lines.map((line) => splitCsvLine(line));

  // 1) 找表头：跳过噪声行，第一个能匹配「交易时间 + 金额」的行即表头
  let headerIndex = -1;
  let columns: ColumnMap | null = null;
  for (let index = 0; index < rows.length; index += 1) {
    if (isNoiseLine(rows[index])) continue;
    const matched = matchHeader(rows[index]);
    if (matched) {
      headerIndex = index;
      columns = matched;
      break;
    }
  }

  if (columns === null || headerIndex < 0) {
    throw new CsvParseError("未找到账单表头（需要同时包含交易时间与金额列）");
  }

  const missing = (["occurredAt", "amount", "externalId"] as const).filter(
    (key) => columns?.[key] === undefined,
  );
  if (missing.length > 0) {
    const labels: Record<string, string> = {
      occurredAt: "交易时间",
      amount: "金额",
      externalId: "交易单号",
    };
    throw new CsvParseError(
      `表头缺少必要列：${missing.map((key) => labels[key]).join(", ")}`,
    );
  }

  const source = detectSource(lines);
  const parsedRows: ImportParsedRow[] = [];
  let skipped = 0;
  let dataRows = 0;
  let failed = 0;

  const pushFailed = (
    rowNumber: number,
    reason: string,
    partial: Partial<Pick<ImportParsedRow, "occurredAt" | "amount" | "direction">> = {},
  ) => {
    failed += 1;
    parsedRows.push({
      rowNumber,
      occurredAt: partial.occurredAt ?? null,
      merchant: "未识别商户",
      note: null,
      amount: partial.amount ?? null,
      direction: partial.direction ?? null,
      externalId: null,
      status: "failed",
      reason,
    });
  };

  for (let index = headerIndex + 1; index < rows.length; index += 1) {
    const row = rows[index];
    const rowNumber = index + 1;

    // 噪声行：跳过，不算数据行，也不算失败
    if (isNoiseLine(row)) {
      skipped += 1;
      continue;
    }
    dataRows += 1;

    const joined = row.join(",");
    const get = (key: ColumnKey) => cell(row, columns?.[key]);

    const merchant = get("merchant");
    const note = get("note");
    const amountRaw = get("amount");
    const timeRaw = get("occurredAt");
    const externalId = get("externalId").replace(/^[\t'"]+/, "");

    // 编码异常：出现替换字符 U+FFFD
    if (joined.includes("\uFFFD")) {
      pushFailed(rowNumber, "编码异常，无法识别");
      continue;
    }
    // 金额或时间缺失（后端 MISSING_COLUMNS）
    if (!amountRaw || !timeRaw) {
      pushFailed(rowNumber, "金额或时间缺失");
      continue;
    }
    // 缺少交易单号（后端 MISSING_EXTERNAL_ID）
    if (!externalId) {
      pushFailed(rowNumber, "缺少交易单号");
      continue;
    }

    const signedCents = parseAmountToCents(amountRaw);
    if (signedCents === null) {
      pushFailed(rowNumber, `无法识别的金额：${amountRaw}`);
      continue;
    }

    const occurredAt = parseOccurredAt(timeRaw);
    if (occurredAt === null) {
      pushFailed(rowNumber, `无法识别的时间：${timeRaw}`);
      continue;
    }

    const direction = parseDirection(get("flow"), signedCents, get("tradeType"), note);

    parsedRows.push({
      rowNumber,
      occurredAt,
      merchant: merchant || "未识别商户",
      note: note || null,
      // 与后端一致：入库金额取绝对值，方向由 direction 表达；0 元保留为 0
      amount: Math.abs(signedCents),
      direction,
      externalId,
      status: "new",
    });
  }

  return {
    fileName,
    size,
    source,
    // 与后端 skipped_lines 语义一致：表头之后的噪声行数
    skippedHeaderRows: skipped,
    totalRows: dataRows,
    newCount: parsedRows.filter((row) => row.status === "new").length,
    duplicated: 0,
    failed,
    rows: parsedRows,
  };
}