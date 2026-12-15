import test from "node:test";
import assert from "node:assert/strict";

import { isPeriod, pickInitialPeriod, withPeriod } from "../lib/period.ts";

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
