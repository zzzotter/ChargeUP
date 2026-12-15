import test from "node:test";
import assert from "node:assert/strict";

import {
  currentPeriod,
  isPeriod,
  periodRange,
  periodRangeLabel,
  pickInitialPeriod,
  withPeriod,
} from "../lib/period.ts";

test("账期校验：只接受 YYYY-MM", () => {
  assert.equal(isPeriod("2026-11"), true);
  assert.equal(isPeriod("2026-01"), true);
  assert.equal(isPeriod("2026-12"), true);
  // 非法月份 / 其他格式 / 空值都不算账期
  assert.equal(isPeriod("2026-13"), false);
  assert.equal(isPeriod("2026-00"), false);
  assert.equal(isPeriod("2026-1"), false);
  assert.equal(isPeriod("202611"), false);
  assert.equal(isPeriod(""), false);
  assert.equal(isPeriod(null), false);
  assert.equal(isPeriod(undefined), false);
});

test("导航链接携带当前账期：仪表盘与账本", () => {
  assert.equal(withPeriod("/", "2026-11"), "/?month=2026-11");
  assert.equal(withPeriod("/ledger", "2026-11"), "/ledger?month=2026-11");
});

test("首次进入：分享链接里的账期优先于上次选择", () => {
  assert.equal(
    pickInitialPeriod({ fromUrl: "2026-10", stored: "2026-09", latest: "2026-12" }),
    "2026-10",
  );
});

test("导航回来：没有 URL 账期时沿用本次会话上次选的账期，不再回到最新账期", () => {
  assert.equal(pickInitialPeriod({ fromUrl: null, stored: "2026-09", latest: "2026-12" }), "2026-09");
});

test("真正首次进入：没有 URL、没有历史选择时停在最新账期", () => {
  assert.equal(pickInitialPeriod({ fromUrl: null, stored: null, latest: "2026-12" }), "2026-12");
  assert.equal(pickInitialPeriod({ latest: "2026-12" }), "2026-12");
});

test("非法账期一律忽略，回落到下一优先级", () => {
  assert.equal(
    pickInitialPeriod({ fromUrl: "2026-13", stored: "2026-09", latest: "2026-12" }),
    "2026-09",
  );
  assert.equal(
    pickInitialPeriod({ fromUrl: "2026-13", stored: "all", latest: "2026-12" }),
    "2026-12",
  );
});

test("非账期页面原样返回，不污染地址", () => {
  assert.equal(withPeriod("/inbox", "2026-11"), "/inbox");
  assert.equal(withPeriod("/settings", "2026-11"), "/settings");
  assert.equal(withPeriod("/budget", "2026-11"), "/budget");
});

test("账期非法或缺失时原样返回", () => {
  assert.equal(withPeriod("/ledger", null), "/ledger");
  assert.equal(withPeriod("/ledger", undefined), "/ledger");
  assert.equal(withPeriod("/ledger", "2026-13"), "/ledger");
  assert.equal(withPeriod("/", ""), "/");
});

test("已有查询参数时追加账期，不覆盖其他筛选", () => {
  assert.equal(withPeriod("/ledger?page=2", "2026-11"), "/ledger?page=2&month=2026-11");
  assert.equal(
    withPeriod("/ledger?source=WECHAT&page=2", "2026-11"),
    "/ledger?source=WECHAT&page=2&month=2026-11",
  );
});

test("账期日期范围：起始日 1 时就是自然月", () => {
  assert.deepEqual(periodRange("2026-11", 1), { start: "2026-11-01", end: "2026-11-30" });
  assert.deepEqual(periodRange("2026-11"), { start: "2026-11-01", end: "2026-11-30" });
  assert.deepEqual(periodRange("2026-02", 1), { start: "2026-02-01", end: "2026-02-28" });
});

test("账期日期范围：自定义起始日到次月前一天", () => {
  assert.deepEqual(periodRange("2026-11", 15), { start: "2026-11-15", end: "2026-12-14" });
  assert.deepEqual(periodRange("2026-12", 15), { start: "2026-12-15", end: "2027-01-14" });
  assert.deepEqual(periodRange("2026-01", 28), { start: "2026-01-28", end: "2026-02-27" });
});

test("账期日期范围：起始日越界按 1–28 收敛", () => {
  assert.deepEqual(periodRange("2026-11", 0), periodRange("2026-11", 1));
  assert.deepEqual(periodRange("2026-11", 99), periodRange("2026-11", 28));
});

test("账期 subtitle 文案", () => {
  assert.equal(periodRangeLabel("2026-11", 15), "2026-11-15 ~ 2026-12-14");
  assert.equal(periodRangeLabel("2026-11", 1), "2026-11-01 ~ 2026-11-30");
});

test("「现在属于哪个账期」：起始日 1 时就是自然月", () => {
  assert.equal(currentPeriod(1, new Date("2026-12-10T04:00:00Z")), "2026-12");
  assert.equal(currentPeriod(1, new Date("2026-01-01T04:00:00Z")), "2026-01");
});

test("「现在属于哪个账期」：起始日 15 时，还没到起始日就仍算上月", () => {
  // 北京时间 2026-12-10 08:00 → 12 月账期从 12-15 才开始，所以属于 11 月
  assert.equal(currentPeriod(15, new Date("2026-12-10T00:00:00Z")), "2026-11");
  // 北京时间 2026-12-20 → 属于 12 月
  assert.equal(currentPeriod(15, new Date("2026-12-20T04:00:00Z")), "2026-12");
  // 跨年：北京时间 2026-01-05 → 仍属于 2025-12 账期
  assert.equal(currentPeriod(15, new Date("2026-01-05T04:00:00Z")), "2025-12");
});
