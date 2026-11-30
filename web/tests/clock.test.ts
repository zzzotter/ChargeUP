import test from "node:test";
import assert from "node:assert/strict";

import { APP_TIME_ZONE, currentMonth, todayISO } from "../lib/clock.ts";

test("时区固定为 Asia/Shanghai", () => {
  assert.equal(APP_TIME_ZONE, "Asia/Shanghai");
});

test("todayISO 输出 YYYY-MM-DD", () => {
  assert.equal(todayISO(new Date("2026-11-30T04:00:00Z")), "2026-11-30");
});

test("todayISO 跨 UTC 日期边界：+08:00 已进入次日", () => {
  // UTC 2026-11-30T16:00:00Z = 上海 2026-12-01T00:00:00+08:00
  assert.equal(todayISO(new Date("2026-11-30T16:00:00Z")), "2026-12-01");
  assert.equal(todayISO(new Date("2026-11-30T15:59:59Z")), "2026-11-30");
});

test("currentMonth 跟随服务端时区换月", () => {
  assert.equal(currentMonth(new Date("2026-11-30T15:59:59Z")), "2026-11");
  assert.equal(currentMonth(new Date("2026-11-30T16:00:00Z")), "2026-12");
});

test("跨年后仍是 12 月而不是 1 月", () => {
  assert.equal(currentMonth(new Date("2026-12-31T17:00:00Z")), "2027-01");
});