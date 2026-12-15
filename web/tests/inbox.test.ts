import test from "node:test";
import assert from "node:assert/strict";

import {
  guessKeyword,
  isPageFullySelected,
  pageSelection,
  sumSelectedAmount,
  togglePageSelection,
  toggleSelection,
} from "../lib/inbox.ts";

const PAGE_1 = ["101", "102", "103", "104", "105"];
const PAGE_3 = ["141", "142", "143"];

test("勾选与取消勾选单条记录", () => {
  assert.deepEqual(toggleSelection([], "101"), ["101"]);
  assert.deepEqual(toggleSelection(["101"], "102"), ["101", "102"]);
  assert.deepEqual(toggleSelection(["101", "102"], "101"), ["102"]);
});

test("全选本页只作用于当前页：48 笔 20/页时第 3 页只选 3 笔", () => {
  const selected = togglePageSelection([], PAGE_3);
  assert.deepEqual(selected, PAGE_3);
  assert.equal(selected.length, 3);
});

test("全选本页不带入其他页的残留选择", () => {
  const stale = ["141", "999"];
  assert.deepEqual(togglePageSelection(stale, PAGE_3), PAGE_3);
});

test("取消全选只摘掉当前页，不影响其他页残留", () => {
  const selected = [...PAGE_3, "999"];
  assert.deepEqual(togglePageSelection(selected, PAGE_3), ["999"]);
});

test("选中数量只算当前页（翻页后的旧 id 不计入）", () => {
  const selected = ["101", "141", "999"];
  assert.deepEqual(pageSelection(selected, PAGE_3), ["141"]);
  assert.equal(pageSelection(selected, PAGE_3).length, 1);
});

test("本页是否已全选", () => {
  assert.equal(isPageFullySelected([], PAGE_1), false);
  assert.equal(isPageFullySelected(["101", "102"], PAGE_1), false);
  assert.equal(isPageFullySelected(PAGE_1, PAGE_1), true);
  // 多选了别的页也不会把本页判定为「未全选」，但「全选」按钮的选中数以本页为准
  assert.equal(isPageFullySelected([...PAGE_1, "999"], PAGE_1), true);
  assert.equal(isPageFullySelected([], []), false);
});

test("空页不会产生选中项", () => {
  assert.deepEqual(togglePageSelection(["101"], []), []);
  assert.deepEqual(pageSelection(["101"], []), []);
});

test("批量归类前的金额合计只累计当前页选中的记录", () => {
  const items = [
    { id: "141", amount: 1200 },
    { id: "142", amount: 800 },
    { id: "143", amount: 500 },
  ];
  assert.equal(sumSelectedAmount(items, ["141", "143", "999"]), 1700);
  assert.equal(sumSelectedAmount(items, []), 0);
});

test("规则关键词预填：优先取商户中的数字片段", () => {
  assert.equal(guessKeyword("未识别商户 8821"), "8821");
  assert.equal(guessKeyword("库迪咖啡（北京）"), "库迪咖啡北京");
  assert.equal(guessKeyword("美团·单车"), "美团单车");
});