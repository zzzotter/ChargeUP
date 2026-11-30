import test from "node:test";
import assert from "node:assert/strict";

import { CsvParseError, parseBillCsv } from "../lib/import-csv.ts";

function build(lines: string[]): string {
  return lines.join("\n");
}

const HEADER = "交易时间,交易对方,商品说明,金额（元）,收/支,交易订单号,交易类型";

test("0 元「不计收支」行入库为 TRANSFER，不再判失败（F-06）", () => {
  const csv = build([
    "支付宝交易记录明细查询",
    HEADER,
    "2026-11-01 10:00:00,某商户,零钱转入,0.00,不计收支,T001,转账",
  ]);
  const preview = parseBillCsv(csv, "a.csv", csv.length);
  assert.equal(preview.failed, 0);
  assert.equal(preview.newCount, 1);
  assert.equal(preview.rows[0].status, "new");
  assert.equal(preview.rows[0].direction, "TRANSFER");
  assert.equal(preview.rows[0].amount, 0);
});

test("收/支 为「/」时按交易类型兜底，不再判失败（F-06）", () => {
  const csv = build([
    HEADER,
    "2026-11-02 11:30:00,星巴克,咖啡,38.00,/,T002,商户消费",
    "2026-11-03 12:00:00,某公司,退款,38.00,/,T003,退款",
    "2026-11-04 13:00:00,某人,转账,12.30,/,T004,转账",
  ]);
  const preview = parseBillCsv(csv, "b.csv", csv.length);
  assert.equal(preview.failed, 0);
  assert.deepEqual(
    preview.rows.map((row) => row.direction),
    ["EXPENSE", "INCOME", "TRANSFER"],
  );
});

test("页脚与分隔线属于噪声行：跳过但不算失败", () => {
  const csv = build([
    HEADER,
    "2026-11-02 11:30:00,星巴克,咖啡,38.00,支出,T002,商户消费",
    "--------------------------------",
    "共 1 笔记录",
    "导出时间：2026-11-05",
  ]);
  const preview = parseBillCsv(csv, "c.csv", csv.length);
  assert.equal(preview.totalRows, 1);
  assert.equal(preview.failed, 0);
  assert.equal(preview.newCount, 1);
});

test("千分位与货币符号金额可解析", () => {
  const csv = build([
    HEADER,
    '2026-11-18 20:14:31,优衣库,羽绒服,"¥1,299.00",支出,T005,商户消费',
  ]);
  const preview = parseBillCsv(csv, "d.csv", csv.length);
  assert.equal(preview.rows[0].amount, 129900);
});

test("坏行只拒识、不抛错：缺金额 / 非法时间", () => {
  const csv = build([
    HEADER,
    "2026-11-15 08:00:00,某商户,缺金额,,支出,T006,商户消费",
    "2026-13-45 99:99:99,某商户,坏时间,12.00,支出,T007,商户消费",
    "2026-11-16 09:10:00,某商户,正常,20.00,支出,T008,商户消费",
  ]);
  const preview = parseBillCsv(csv, "e.csv", csv.length);
  assert.equal(preview.totalRows, 3);
  assert.equal(preview.newCount, 1);
  assert.equal(preview.failed, 2);
  assert.ok(preview.rows.some((row) => row.status === "failed" && row.reason?.includes("金额")));
});

test("缺少交易单号列时给出可读报错", () => {
  const csv = build([
    "交易时间,交易对方,金额（元）,收/支",
    "2026-11-02 11:30:00,星巴克,38.00,支出",
  ]);
  assert.throws(() => parseBillCsv(csv, "f.csv", csv.length), CsvParseError);
});

test("没有表头时给出可读报错", () => {
  const csv = build(["随便一行", "又一行"]);
  assert.throws(() => parseBillCsv(csv, "g.csv", csv.length), CsvParseError);
});

test("来源探测：内容含微信则识别 WECHAT", () => {
  const csv = build([
    "微信支付账单明细",
    "交易时间,交易对方,商品,金额(元),收/支,交易单号,交易类型",
    "2026-11-02 11:30:00,某商户,咖啡,38.00,支出,W001,商户消费",
  ]);
  const preview = parseBillCsv(csv, "h.csv", csv.length);
  assert.equal(preview.source, "WECHAT");
});