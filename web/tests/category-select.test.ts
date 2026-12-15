import test from "node:test";
import assert from "node:assert/strict";

import { isCategoryActive, selectableCategories } from "../lib/category-select.ts";

type Cat = { id: string; type: "EXPENSE" | "INCOME"; isActive?: boolean; name: string };

const CATS: Cat[] = [
  { id: "1", type: "EXPENSE", isActive: true, name: "餐饮" },
  { id: "2", type: "EXPENSE", isActive: false, name: "娱乐" },
  { id: "3", type: "INCOME", isActive: true, name: "工资" },
  { id: "4", type: "EXPENSE", isActive: false, name: "旧分类" },
];

const ids = (list: Cat[]) => list.map((item) => item.id);

test("选择器默认过滤停用分类", () => {
  assert.deepEqual(ids(selectableCategories(CATS)), ["1", "3"]);
});

test("停用分类不再出现在方向选择器里", () => {
  assert.deepEqual(ids(selectableCategories(CATS, { type: "EXPENSE" })), ["1"]);
  assert.deepEqual(ids(selectableCategories(CATS, { type: "INCOME" })), ["3"]);
});

test("缺 isActive 字段按启用处理（兼容旧响应）", () => {
  const legacy: Cat[] = [{ id: "9", type: "EXPENSE", name: "历史分类" }];
  assert.deepEqual(ids(selectableCategories(legacy)), ["9"]);
  assert.equal(isCategoryActive({}), true);
  assert.equal(isCategoryActive({ isActive: false }), false);
});

test("账本筛选可显式包含停用分类（用于看历史）", () => {
  assert.deepEqual(ids(selectableCategories(CATS, { includeInactive: true })), ["1", "2", "3", "4"]);
  assert.deepEqual(ids(selectableCategories(CATS, { includeInactive: true, type: "EXPENSE" })), [
    "1",
    "2",
    "4",
  ]);
});

test("交易详情：当前值即使已停用也要保留，否则下拉框显示不对", () => {
  assert.deepEqual(ids(selectableCategories(CATS, { keepIds: ["2"] })), ["1", "2", "3"]);
  // 仍受方向过滤约束
  assert.deepEqual(ids(selectableCategories(CATS, { type: "EXPENSE", keepIds: ["2", null] })), [
    "1",
    "2",
  ]);
});

test("不修改入参", () => {
  const snapshot = CATS.map((item) => ({ ...item }));
  selectableCategories(CATS, { type: "EXPENSE", keepIds: ["4"] });
  assert.deepEqual(CATS, snapshot);
});