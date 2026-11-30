import test from "node:test";
import assert from "node:assert/strict";

import { formatCents, joinOccurredAt, parseYuanToCents, splitOccurredAt } from "../lib/format.ts";

test("金额全程整数分：元 → 分", () => {
  assert.equal(parseYuanToCents("24.5"), 2450);
  assert.equal(parseYuanToCents("1299"), 129900);
  assert.equal(parseYuanToCents("0.01"), 1);
  assert.equal(parseYuanToCents(" 38.00 "), 3800);
});

test("非法金额返回 null", () => {
  assert.equal(parseYuanToCents(""), null);
  assert.equal(parseYuanToCents("abc"), null);
  assert.equal(parseYuanToCents("1.234"), null);
  assert.equal(parseYuanToCents("-5"), null);
});

test("分 → 展示字符串", () => {
  assert.equal(formatCents(0), "¥0.00");
  assert.equal(formatCents(3800), "¥38.00");
  assert.equal(formatCents(238180), "¥2,381.80");
});

test("occurredAt 拆分与拼装", () => {
  const iso = "2026-11-24T18:20:11+08:00";
  assert.deepEqual(splitOccurredAt(iso), { date: "2026-11-24", time: "18:20" });
  assert.equal(joinOccurredAt("2026-11-24", "18:20"), "2026-11-24T18:20:00+08:00");
  assert.equal(joinOccurredAt("2026-11-24", ""), "2026-11-24T12:00:00+08:00");
});