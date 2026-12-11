import test from "node:test";
import assert from "node:assert/strict";

import {
  dailyCostCents,
  dateDiffDays,
  daysSince,
  firstWornIsValid,
  previewDailyCost,
} from "../lib/wardrobe.ts";

test("已穿天数：首穿为空兜底为 1", () => {
  assert.equal(daysSince(null, "2026-11-30"), 1);
  assert.equal(daysSince(undefined, "2026-11-30"), 1);
});

test("已穿天数：按日历日计算", () => {
  assert.equal(daysSince("2026-11-01T08:00:00+08:00", "2026-11-11"), 10);
  assert.equal(daysSince("2026-11-30T23:30:00+08:00", "2026-11-30"), 1);
});

test("已穿天数：未来日期兜底为 1，不报错", () => {
  assert.equal(daysSince("2026-12-20T00:00:00+08:00", "2026-11-30"), 1);
});

test("日均成本：与后端整数口径一致", () => {
  // 后端 (price + days // 2) // days
  assert.equal(dailyCostCents(30000, 30), 1000);
  assert.equal(dailyCostCents(100, 3), 33);
  assert.equal(dailyCostCents(1000, 3), 333);
  assert.equal(dailyCostCents(129900, 1), 129900);
});

test("日均成本：价格为 0 时为 0（允许保存）", () => {
  assert.equal(dailyCostCents(0, 15), 0);
});

test("日均成本：天数为 0 或负数时按 1 天", () => {
  assert.equal(dailyCostCents(5000, 0), 5000);
  assert.equal(dailyCostCents(5000, -3), 5000);
});

test("实时预览与分步计算一致", () => {
  assert.deepEqual(previewDailyCost(129900, "2026-11-01T00:00:00+08:00", "2026-11-30"), {
    daysSince: 29,
    dailyCost: dailyCostCents(129900, 29),
  });
});

test("首穿日期不得早于购入日期", () => {
  assert.equal(firstWornIsValid("2026-11-01T00:00:00+08:00", null), true);
  assert.equal(firstWornIsValid("2026-11-01T00:00:00+08:00", "2026-11-05T00:00:00+08:00"), true);
  assert.equal(firstWornIsValid("2026-11-01T00:00:00+08:00", "2026-10-25T00:00:00+08:00"), false);
});

test("日期差：跨月与跨年", () => {
  assert.equal(dateDiffDays("2026-12-01", "2026-11-30"), 1);
  assert.equal(dateDiffDays("2027-01-01", "2026-12-31"), 1);
  assert.equal(dateDiffDays("2026-03-01", "2026-02-28"), 1);
});