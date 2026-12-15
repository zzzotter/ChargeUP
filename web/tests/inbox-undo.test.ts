import test from "node:test";
import assert from "node:assert/strict";

import { undoClassify } from "../lib/api/client.ts";

/**
 * 「撤销上一步」的 HTTP 契约（FE-01）：
 * 原状态为未分类 → 逐条 PATCH `categoryId=null`（后端显式 null 等价清空分类，记录回到收件箱）；
 * 原状态有分类 → 复用 batchClassify 归回原分类。
 * 这里用假 fetch 校验请求路径、方法与请求体，不依赖真实服务。
 */

type Call = { url: string; method: string; body: unknown };

const calls: Call[] = [];
let responder: (call: Call) => { status: number; payload: unknown } = () => ({
  status: 200,
  payload: {},
});

const realFetch = globalThis.fetch;

function installFetch() {
  calls.length = 0;
  globalThis.fetch = (async (input: unknown, init?: RequestInit) => {
    const call: Call = {
      url: String(input),
      method: (init?.method ?? "GET").toUpperCase(),
      body: typeof init?.body === "string" ? JSON.parse(init.body) : null,
    };
    calls.push(call);
    const { status, payload } = responder(call);
    return new Response(JSON.stringify(payload), {
      status,
      headers: { "content-type": "application/json" },
    });
  }) as typeof fetch;
}

test.after(() => {
  globalThis.fetch = realFetch;
});

test("撤销未分类记录：逐条 PATCH categoryId=null，记录回到收件箱", async () => {
  installFetch();
  responder = () => ({ status: 200, payload: { id: "1" } });

  const result = await undoClassify([
    { id: "101", categoryId: null },
    { id: "102", categoryId: null },
  ]);

  assert.deepEqual(result, { reverted: 2, failed: 0 });
  assert.equal(calls.length, 2);
  for (const call of calls) {
    assert.equal(call.method, "PATCH");
    assert.match(call.url, /\/transactions\/(101|102)$/);
    assert.deepEqual(call.body, { categoryId: null });
  }
});

test("撤销到原分类：复用 batchClassify，同分类合为一次请求", async () => {
  installFetch();
  responder = () => ({ status: 200, payload: { updated: 2, failed: [], rule: null } });

  const result = await undoClassify([
    { id: "201", categoryId: "7" },
    { id: "202", categoryId: "7" },
  ]);

  assert.deepEqual(result, { reverted: 2, failed: 0 });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].method, "POST");
  assert.match(calls[0].url, /\/transactions\/batch-classify$/);
  assert.deepEqual(calls[0].body, { ids: ["201", "202"], categoryId: "7" });
});

test("混合原状态：未分类走 PATCH、原分类走批量归类", async () => {
  installFetch();
  responder = (call) =>
    call.method === "PATCH"
      ? { status: 200, payload: { id: "1" } }
      : { status: 200, payload: { updated: 1, failed: [], rule: null } };

  const result = await undoClassify([
    { id: "301", categoryId: null },
    { id: "302", categoryId: "9" },
  ]);

  assert.deepEqual(result, { reverted: 2, failed: 0 });
  assert.deepEqual(
    calls.map((call) => call.method),
    ["PATCH", "POST"],
  );
});

test("单条失败不影响其他条，失败数按记录计", async () => {
  installFetch();
  responder = (call) =>
    call.url.endsWith("/402")
      ? { status: 500, payload: { code: "HTTP_ERROR", message: "服务异常" } }
      : { status: 200, payload: { id: "1" } };

  const result = await undoClassify([
    { id: "401", categoryId: null },
    { id: "402", categoryId: null },
  ]);

  assert.deepEqual(result, { reverted: 1, failed: 1 });
});

test("空入参不发请求", async () => {
  installFetch();
  const result = await undoClassify([]);
  assert.deepEqual(result, { reverted: 0, failed: 0 });
  assert.equal(calls.length, 0);
});