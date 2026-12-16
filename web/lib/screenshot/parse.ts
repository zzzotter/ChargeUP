/**
 * OCR 文本行 → 结构化候选记录的启发式解析。
 *
 * 账单截图版式不统一，这里的日期 / 商户 / 金额 / 方向判断都属于“尽力而为”：
 * 解析结果会在确认页逐行展示并允许修改、删除、跳过，因此本模块宁可保留候选，
 * 也不轻易丢弃，避免漏掉真实记录。
 */
import type { OcrLine } from "./ocr";
import type { ScreenshotCandidate, ScreenshotDirection } from "./types";

/** 数字字符串（可含千分位 / 两位小数）→ 整数分 */
function numberToCents(raw: string): number | null {
  const s = raw.replace(/,/g, "").trim();
  if (!/^\d+(\.\d{1,2})?$/.test(s)) return null;
  const [whole, fraction = ""] = s.split(".");
  return Number(whole) * 100 + Number((fraction + "00").slice(0, 2));
}

/** 从一行文本中提取金额（整数分）；识别不到返回 null */
function extractAmountCents(text: string): number | null {
  // 1) 优先识别带货币符号的金额
  const withSymbol = text.match(/[¥￥]\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)/);
  if (withSymbol) {
    const cents = numberToCents(withSymbol[1]);
    if (cents !== null && cents > 0) return cents;
  }

  // 2) 去掉日期 / 时间后再找数字，金额通常是行内最靠右、且带小数的那个
  const cleaned = text
    .replace(/\d{4}[-/.]\d{1,2}[-/.]\d{1,2}/g, " ")
    .replace(/\d{1,2}[-/.]\d{1,2}(?:\s|$)/g, " ")
    .replace(/\d{1,2}:\d{2}(?::\d{2})?/g, " ");

  const numbers = [...cleaned.matchAll(/[0-9][0-9,]*(?:\.[0-9]{1,2})?/g)]
    .map((match) => match[0])
    .filter((value) => value.replace(/[,.]/g, "").length > 0);
  if (numbers.length === 0) return null;

  const decimals = numbers.filter((value) => value.includes("."));
  const pick = decimals.length > 0 ? decimals[decimals.length - 1] : numbers[numbers.length - 1];
  const cents = numberToCents(pick);
  return cents !== null && cents > 0 ? cents : null;
}

/** 提取交易时间，缺省 12:00 */
function extractTime(text: string): string {
  const match = text.match(/(\d{1,2}):(\d{2})/);
  if (!match) return "12:00";
  return `${match[1].padStart(2, "0")}:${match[2]}`;
}

function pad2(value: number): string {
  return String(value).padStart(2, "0");
}

/** 提取日期，识别不到时使用默认日期；返回 ISO 8601（+08:00） */
function extractOccurredAt(text: string, year: number, defaultDate: string): string {
  const time = extractTime(text);

  const full = text.match(/(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})/);
  if (full) {
    return `${full[1]}-${pad2(Number(full[2]))}-${pad2(Number(full[3]))}T${time}:00+08:00`;
  }

  const monthDay = text.match(/(\d{1,2})[-/.月](\d{1,2})/);
  if (monthDay) {
    return `${year}-${pad2(Number(monthDay[1]))}-${pad2(Number(monthDay[2]))}T${time}:00+08:00`;
  }

  // 行内没有日期，落到默认日期，提示用户在确认页核对
  return `${defaultDate}T${time}:00+08:00`;
}

/** 方向：出现加号或收入 / 退款类字样判为收入，否则默认支出 */
function extractDirection(text: string): ScreenshotDirection {
  if (/\+|收入|退款|退回|入账|已收/.test(text)) return "INCOME";
  return "EXPENSE";
}

/** 去掉金额、日期、时间、方向符号后，剩余文本作为商户名 */
function extractMerchant(text: string): string {
  const cleaned = text
    // 先整体清除“货币符号 + 金额”，避免符号残留或金额被后续日期正则误拆
    .replace(/[¥￥]\s*[0-9][0-9,]*(?:\.[0-9]{1,2})?/g, " ")
    .replace(/\d{1,2}:\d{2}(?::\d{2})?/g, " ")
    .replace(/\d{4}[-/.]\d{1,2}[-/.]\d{1,2}/g, " ")
    // 金额已在前面清除，这里的月日不会再误匹配小数
    .replace(/\d{1,2}[-/.]\d{1,2}/g, " ")
    .replace(/[0-9][0-9,]*(?:\.[0-9]{1,2})?/g, " ")
    .replace(/[+\-]/g, " ")
    .replace(/收入|支出|退款|已收|已付/g, " ");
  return cleaned.replace(/\s+/g, " ").trim().slice(0, 255);
}

export type ParseOptions = {
  /** 只有月日、没有年份时使用的年份 */
  year: number;
  /** 行内识别不到日期时使用的默认日期，格式 YYYY-MM-DD */
  defaultDate: string;
};

/** 把 OCR 文本行批量解析为候选记录 */
export function parseOcrLines(lines: OcrLine[], options: ParseOptions): ScreenshotCandidate[] {
  const candidates: ScreenshotCandidate[] = [];
  let sequence = 0;

  for (const line of lines) {
    const text = line.text;
    const amount = extractAmountCents(text);
    if (amount === null) continue; // 没有金额的标题 / 表头 / 说明行不生成候选

    sequence += 1;
    candidates.push({
      clientId: `c${sequence}`,
      merchant: extractMerchant(text),
      amount,
      direction: extractDirection(text),
      occurredAt: extractOccurredAt(text, options.year, options.defaultDate),
      note: "",
      keep: true,
    });
  }

  return candidates;
}
