/**
 * 统一的「今天 / 本月」来源（F-07）。
 *
 * 设计约束：
 * - 时区固定为 Asia/Shanghai，与服务端 `APP_TZ` 一致；这样 SSR 首屏与浏览器水合
 *   得到同一个日期，不会因为运行环境时区不同而闪烁或校验不一致。
 * - 纯函数，可传 `now` 便于测试；不读 `process.env`，客户端/服务端通用。
 */

export const APP_TIME_ZONE = "Asia/Shanghai";

/** 服务端时区下的当天，如 "2026-11-30" */
export function todayISO(now: Date = new Date()): string {
  const formatter = new Intl.DateTimeFormat("en-CA", {
    timeZone: APP_TIME_ZONE,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
  const parts = Object.fromEntries(
    formatter
      .formatToParts(now)
      .filter((part) => part.type !== "literal")
      .map((part) => [part.type, part.value]),
  );
  return `${parts.year}-${parts.month}-${parts.day}`;
}

/** 服务端时区下的当月，如 "2026-11" */
export function currentMonth(now: Date = new Date()): string {
  return todayISO(now).slice(0, 7);
}