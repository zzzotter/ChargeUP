import test from "node:test";
import assert from "node:assert/strict";

import { uploadWardrobeImage } from "../lib/api/client.ts";

/**
 * 衣橱图片上传的 HTTP 契约（FE-08 / §5.2）：
 * POST /wardrobe-items/image，multipart/form-data，字段名 file，返回 { imageUrl, imageHash }。
 */

type Call = { url: string; method: string; body: unknown; contentType: string | null };

const calls: Call[] = [];
let responder: () => { status: number; payload: unknown } = () => ({
  status: 200,
  payload: { imageUrl: "/uploads/wardrobe/2026/12/abc.png", imageHash: "f".repeat(64) },
});

const realFetch = globalThis.fetch;

function installFetch() {
  calls.length = 0;
  globalThis.fetch = (async (input: unknown, init?: RequestInit) => {
    const headers = (init?.headers ?? {}) as Record<string, string>;
    calls.push({
      url: String(input),
      method: (init?.method ?? "GET").toUpperCase(),
      body: init?.body,
      contentType: headers["Content-Type"] ?? headers["content-type"] ?? null,
    });
    const { status, payload } = responder();
    return new Response(JSON.stringify(payload), {
      status,
      headers: { "content-type": "application/json" },
    });
  }) as typeof fetch;
}

test.after(() => {
  globalThis.fetch = realFetch;
});

test("上传图片：multipart 提交文件字段，返回服务端地址与哈希", async () => {
  installFetch();
  const file = new File([new Uint8Array([0x89, 0x50, 0x4e, 0x47])], "item.png", {
    type: "image/png",
  });

  const result = await uploadWardrobeImage(file);

  assert.deepEqual(result, {
    imageUrl: "/uploads/wardrobe/2026/12/abc.png",
    imageHash: "f".repeat(64),
  });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].method, "POST");
  assert.match(calls[0].url, /\/wardrobe-items\/image$/);

  const body = calls[0].body;
  assert.ok(body instanceof FormData, "请求体应为 FormData");
  const sent = body.get("file");
  assert.ok(sent instanceof File);
  assert.equal(sent.name, "item.png");
  assert.equal(sent.type, "image/png");
  // FormData 由浏览器自己带 boundary，不能手写 content-type
  assert.equal(calls[0].contentType, null);
});

test("上传被拒绝时抛出可读错误（类型 / 体积）", async () => {
  installFetch();
  responder = () => ({
    status: 422,
    payload: {
      code: "VALIDATION_ERROR",
      message: "只支持 jpg / png / webp 图片",
      details: {
        requestId: "req-1",
        errors: [{ loc: ["body", "file"], type: "value_error", msg: "只支持 jpg / png / webp 图片" }],
      },
    },
  });

  const file = new File(["not an image"], "bill.csv", { type: "text/csv" });

  await assert.rejects(
    () => uploadWardrobeImage(file),
    (error: unknown) => {
      const apiError = error as { message: string; fieldErrors: Array<{ field: string; reason: string }> };
      assert.equal(apiError.message, "只支持 jpg / png / webp 图片");
      assert.deepEqual(apiError.fieldErrors, [
        { field: "body.file", reason: "只支持 jpg / png / webp 图片" },
      ]);
      return true;
    },
  );
});