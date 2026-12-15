/**
 * 账期（FE-05）的纯函数部分：查询参数名、校验与导航链接拼装。
 *
 * 全局账期的持有者在 `lib/period-context.tsx`（需要 React）；
 * 这里只放纯逻辑，便于用 node:test 直接验证。
 */
// 显式相对路径 + .ts 扩展：Node 原生 test runner 直接跑 TS 时需要（同 lib/wardrobe.ts）
import { todayISO } from "./clock.ts";

/** 账期在 URL 上的查询参数名，与后端统计接口的 month 参数一致 */
export const PERIOD_QUERY_KEY = "month";

/** 账期主标识 "YYYY-MM"（§2.4）；空字符串表示「不限月份」，只有账本筛选会用到 */
const PERIOD_PATTERN = /^\d{4}-(0[1-9]|1[0-2])$/;

/** 只有按账期展示的页面才在导航链接里带账期，其余页面带上没有意义 */
const PERIOD_SCOPED_PATHS = ["/", "/ledger"] as const;

export function isPeriod(value: string | null | undefined): value is string {
  return typeof value === "string" && PERIOD_PATTERN.test(value);
}

/**
 * 决定进入应用时停在哪个账期（FE-05）：
 * 分享链接里的账期 > 本次会话上次选的账期 > 最新账期。
 * `latest` 由调用方按服务端时区的当月传入，保证这里是纯函数、可单测。
 */
export function pickInitialPeriod(input: {
  fromUrl?: string | null;
  stored?: string | null;
  latest: string;
}): string {
  if (isPeriod(input.fromUrl)) return input.fromUrl;
  if (isPeriod(input.stored)) return input.stored;
  return input.latest;
}

/**
 * 给导航链接带上当前账期：`/` → `/?month=2026-11`，`/ledger` → `/ledger?month=2026-11`。
 * 不是账期页面、或账期非法时原样返回。
 */
export function withPeriod(href: string, month: string | null | undefined): string {
  if (!isPeriod(month)) return href;

  const [pathname, search = ""] = href.split("?");
  if (!PERIOD_SCOPED_PATHS.some((path) => pathname === path)) return href;

  const params = new URLSearchParams(search);
  params.set(PERIOD_QUERY_KEY, month);
  return `${pathname}?${params.toString()}`;
}

/**
 * 账期的具体起止日期（含首尾，§2.4）：起始日为 1 时就是自然月。
 * 例：2026-11 + 15 → { start: "2026-11-15", end: "2026-12-14" }。
 */
export function periodRange(period: string, startDay: number = 1): { start: string; end: string } {
  const year = Number(period.slice(0, 4));
  const month = Number(period.slice(5, 7));
  const day = Math.min(Math.max(Math.trunc(startDay) || 1, 1), 28);

  const start = new Date(Date.UTC(year, month - 1, day));
  // 止 = 下个账期起始日前一天
  const end = new Date(Date.UTC(year, month, day) - 86_400_000);
  return { start: isoDate(start), end: isoDate(end) };
}

/** 「2026-11-15 ~ 2026-12-14」，用于账期 subtitle */
export function periodRangeLabel(period: string, startDay: number = 1): string {
  const { start, end } = periodRange(period, startDay);
  return `${start} ~ ${end}`;
}

/**
 * 「现在属于哪个账期」（BE-06）：账单起始日为 15 时，12-10 仍属于 11 月账期。
 * 首次进入应用时的默认账期用它，保证不会跳到还没开始的账期。
 */
export function currentPeriod(startDay: number = 1, now: Date = new Date()): string {
  const today = todayISO(now);
  const day = Math.min(Math.max(Math.trunc(startDay) || 1, 1), 28);
  const year = Number(today.slice(0, 4));
  const month = Number(today.slice(5, 7));
  if (day > 1 && Number(today.slice(8, 10)) < day) {
    return month === 1 ? `${year - 1}-12` : `${year}-${String(month - 1).padStart(2, "0")}`;
  }
  return today.slice(0, 7);
}

function isoDate(date: Date): string {
  const year = date.getUTCFullYear();
  const month = String(date.getUTCMonth() + 1).padStart(2, "0");
  const day = String(date.getUTCDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}
