import test from "node:test";
import assert from "node:assert/strict";

import { batchSoftDelete } from "../lib/api/client.ts";

/**
 * 批量软删除的 HTTP 契约（FE-03 / §5.1）：
 * POST /transactions/batch-soft-delete，请求 { ids }，响应 { deleted }。
 * 这里用假 fetch 校验路径、方法与请求体，不依赖真实服务。
 */

type Call = { url: string; method: string; body: unknown };

const calls: Call[] = [];
let responder: (call: Call) => { status: number; payload: unknown } = () => ({
  status: 200,
  payload: { deleted: 0 },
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

test("批量软删除：一次请求提交全部 id，返回实际删除条数", async () => {
  installFetch();
  responder = () => ({ status: 200, payload: { deleted: 2 } });

  const result = await batchSoftDelete(["101", "102"]);

  assert.deepEqual(result, { deleted: 2 });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].method, "POST");
  assert.match(calls[0].url, /\/transactions\/batch-soft-delete$/);
  assert.deepEqual(calls[0].body, { ids: ["101", "102"] });
});

test("不存在或已删除的 id 由后端跳过，前端按 deleted 提示", async () => {
  installFetch();
  responder = () => ({ status: 200, payload: { deleted: 1 } });

  const result = await batchSoftDelete(["201", "202"]);

  assert.equal(result.deleted, 1);
  assert.deepEqual(calls[0].body, { ids: ["201", "202"] });
});

test("服务端失败时抛出可读错误，不吞掉", async () => {
  installFetch();
  responder = () => ({
    status: 500,
    payload: { code: "HTTP_ERROR", message: "服务异常，请稍后重试" },
  });

  await assert.rejects(
    () => batchSoftDelete(["301"]),
    (error: unknown) => (error as { message: string }).message === "服务异常，请稍后重试",
  );
});