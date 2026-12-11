import test from "node:test";
import assert from "node:assert/strict";

import {
  abandonedSavings,
  awaitingCount,
  averageCoolingHours,
  decisionLabel,
  filterByGroup,
  formatRemaining,
  groupOf,
  interceptionRate,
} from "../lib/intents.ts";
import type { PurchaseIntent } from "../lib/api/types.ts";

function makeIntent(overrides: Partial<PurchaseIntent>): PurchaseIntent {
  return {
    id: "1",
    itemName: "测试",
    price: 10000,
    imageUrl: null,
    link: null,
    reason: null,
    status: "CREATED",
    coolingEndsAt: null,
    decision: null,
    deferredOnce: false,
    createdAt: "2026-12-01T00:00:00+08:00",
    expired: false,
    ...overrides,
  };
}

test("状态分组：与后端枚举一致", () => {
  assert.equal(groupOf(makeIntent({ status: "CREATED" })), "CREATED");
  assert.equal(groupOf(makeIntent({ status: "COOLING_DOWN", expired: false })), "COOLING");
  assert.equal(groupOf(makeIntent({ status: "COOLING_DOWN", expired: true })), "AWAITING");
  assert.equal(groupOf(makeIntent({ status: "DECIDED", decision: "BOUGHT" })), "DECIDED");
});

test("状态分组：DECIDED 优先于 expired", () => {
  assert.equal(
    groupOf(makeIntent({ status: "DECIDED", decision: "ABANDONED", expired: true })),
    "DECIDED",
  );
});

test("按组筛选与全部", () => {
  const list = [
    makeIntent({ id: "1", status: "CREATED" }),
    makeIntent({ id: "2", status: "COOLING_DOWN", expired: false }),
    makeIntent({ id: "3", status: "COOLING_DOWN", expired: true }),
    makeIntent({ id: "4", status: "DECIDED", decision: "BOUGHT" }),
  ];
  assert.equal(filterByGroup(list, "ALL").length, 4);
  assert.deepEqual(filterByGroup(list, "COOLING").map((i) => i.id), ["2"]);
  assert.deepEqual(filterByGroup(list, "AWAITING").map((i) => i.id), ["3"]);
});

test("拦截率：放弃数 ÷ 已决策数", () => {
  const list = [
    makeIntent({ status: "DECIDED", decision: "ABANDONED" }),
    makeIntent({ status: "DECIDED", decision: "BOUGHT" }),
    makeIntent({ status: "DECIDED", decision: "ABANDONED" }),
    makeIntent({ status: "COOLING_DOWN", expired: false }),
  ];
  assert.equal(interceptionRate(list), 2 / 3);
  assert.equal(interceptionRate([]), 0);
});

test("到期提醒数只统计冷静期已结束的意图", () => {
  const list = [
    makeIntent({ status: "COOLING_DOWN", expired: true }),
    makeIntent({ status: "COOLING_DOWN", expired: false }),
    makeIntent({ status: "CREATED" }),
    makeIntent({ status: "DECIDED", decision: "BOUGHT" }),
  ];
  assert.equal(awaitingCount(list), 1);
});

test("放弃省下金额按整数分累加", () => {
  const list = [
    makeIntent({ status: "DECIDED", decision: "ABANDONED", price: 19900 }),
    makeIntent({ status: "DECIDED", decision: "ABANDONED", price: 30100 }),
    makeIntent({ status: "DECIDED", decision: "BOUGHT", price: 99900 }),
  ];
  assert.equal(abandonedSavings(list), 50000);
});

test("平均冷静时长按计划窗口计算（含一次延期）", () => {
  const list = [
    makeIntent({
      status: "DECIDED",
      decision: "BOUGHT",
      createdAt: "2026-12-01T00:00:00+08:00",
      coolingEndsAt: "2026-12-03T00:00:00+08:00",
    }),
    makeIntent({
      createdAt: "2026-12-01T00:00:00+08:00",
      coolingEndsAt: "2026-12-05T00:00:00+08:00",
    }),
  ];
  assert.equal(averageCoolingHours(list), 72);
  assert.equal(averageCoolingHours([]), null);
});

test("剩余时间文案", () => {
  assert.equal(formatRemaining(90_000, false), "1 天 1 小时");
  assert.equal(formatRemaining(3_600, false), "1 小时 0 分");
  assert.equal(formatRemaining(600, false), "10 分钟");
  assert.equal(formatRemaining(0, false), "已到期");
  assert.equal(formatRemaining(100, true), "已到期");
});

test("决策文案与枚举一致", () => {
  assert.equal(decisionLabel(makeIntent({ decision: "BOUGHT" })), "已买下");
  assert.equal(decisionLabel(makeIntent({ decision: "ABANDONED" })), "已放弃");
  assert.equal(decisionLabel(makeIntent({ decision: "DEFERRED" })), "已延期（仅一次）");
  assert.equal(decisionLabel(makeIntent({ decision: null })), null);
});