import test from "node:test";
import assert from "node:assert/strict";

import {
  abandonedSavings,
  awaitingCount,
  averageCoolingHours,
  canDecide,
  canDefer,
  decisionLabel,
  decisionNextStep,
  filterByGroup,
  formatCountdown,
  formatRemaining,
  formatSimilarity,
  formatWorkHours,
  groupOf,
  interceptionRate,
  nameSimilarity,
  normalizeIntentName,
  personaLabel,
  priceSimilarity,
  similarityLabel,
  similarityScore,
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

test("可决策 / 可延期：只有冷静期中可操作", () => {
  assert.equal(canDecide(makeIntent({ status: "CREATED" })), false);
  assert.equal(canDecide(makeIntent({ status: "COOLING_DOWN" })), true);
  assert.equal(canDecide(makeIntent({ status: "DECIDED", decision: "BOUGHT" })), false);

  assert.equal(canDefer(makeIntent({ status: "COOLING_DOWN", deferredOnce: false })), true);
  assert.equal(canDefer(makeIntent({ status: "COOLING_DOWN", deferredOnce: true })), false);
  assert.equal(canDefer(makeIntent({ status: "CREATED" })), false);
});

test("倒计时格式化：天 + HH:MM:SS，归零后不出现负数", () => {
  const oneDay = 24 * 3600 * 1000;
  assert.deepEqual(formatCountdown(oneDay + 3_723_000), { days: 1, clock: "01:02:03" });
  assert.deepEqual(formatCountdown(59_000), { days: 0, clock: "00:00:59" });
  assert.deepEqual(formatCountdown(0), { days: 0, clock: "00:00:00" });
  assert.deepEqual(formatCountdown(-5000), { days: 0, clock: "00:00:00" });
});

test("决策后的下一步提示", () => {
  assert.match(decisionNextStep(makeIntent({ decision: "BOUGHT" })) ?? "", /快捷填写/);
  assert.match(decisionNextStep(makeIntent({ decision: "ABANDONED" })) ?? "", /省下/);
  assert.match(decisionNextStep(makeIntent({ decision: "DEFERRED" })) ?? "", /48 小时/);
  assert.equal(decisionNextStep(makeIntent({ decision: null })), null);
});

test("名称归一化：去掉空白与中英文标点", () => {
  assert.equal(normalizeIntentName(" Sony   WH-1000XM5 "), "sonywh1000xm5");
  assert.equal(normalizeIntentName("降噪耳机（二代）"), "降噪耳机二代");
});

test("名称相似度：同名为 1，无交集为 0", () => {
  assert.equal(nameSimilarity("降噪耳机", "降噪耳机"), 1);
  assert.equal(nameSimilarity("降噪耳机", "机械键盘"), 0);
  // 降噪耳机 → {降噪, 噪耳, 耳机}；无线降噪耳机 → {无线, 线降, 降噪, 噪耳, 耳机}
  assert.equal(nameSimilarity("降噪耳机", "无线降噪耳机"), 3 / 5);
});

test("价格接近度：相等为 1，差一半为 0.5", () => {
  assert.equal(priceSimilarity(10000, 10000), 1);
  assert.equal(priceSimilarity(10000, 5000), 0.5);
  assert.equal(priceSimilarity(0, 0), 1);
  assert.equal(priceSimilarity(0, 100), 0);
});

test("综合相似度：名称 0.8 + 价格 0.2（与后端同口径）", () => {
  const score = similarityScore("降噪耳机", 189900, "无线降噪耳机", 99900);
  const expected = Math.round((0.8 * 0.6 + 0.2 * (1 - 90000 / 189900)) * 10_000) / 10_000;
  assert.equal(score, expected);
  assert.equal(similarityScore("降噪耳机", 100, "降噪耳机", 100), 1);
});

test("相似度分档与百分比展示", () => {
  assert.equal(similarityLabel(0.9), "同款不同代");
  assert.equal(similarityLabel(0.55), "视觉相似");
  assert.equal(similarityLabel(0.31), "参考同类");
  assert.equal(formatSimilarity(0.4231), "42%");
  assert.equal(formatSimilarity(0), "0%");
  assert.equal(formatSimilarity(1), "100%");
});

test("人设标签与枚举一致", () => {
  assert.equal(personaLabel("DIRECT"), "直言");
  assert.equal(personaLabel("GENTLE"), "委婉");
  assert.equal(personaLabel("RATIONAL"), "理性");
});

test("工时换算展示：一位小数、整数不带零、未设置为 null", () => {
  assert.equal(formatWorkHours(2.4), "2.4 小时");
  assert.equal(formatWorkHours(48), "48 小时");
  assert.equal(formatWorkHours(0.5), "0.5 小时");
  assert.equal(formatWorkHours(null), null);
  assert.equal(formatWorkHours(undefined), null);
});