import test from "node:test";
import assert from "node:assert/strict";

import { resolveAssetPath } from "../lib/asset-url.ts";

const PATH = "/uploads/wardrobe/2026/12/abc.png";

test("同源（空基址 / 开发桩）：站内路径原样使用", () => {
  assert.equal(resolveAssetPath(PATH, ""), PATH);
  assert.equal(resolveAssetPath(PATH, "   "), PATH);
  // 相对基址（同源反向代理）同样原样使用
  assert.equal(resolveAssetPath(PATH, "/api/v1"), PATH);
});

test("直连后端开发：补上后端源，避免图片 404", () => {
  assert.equal(resolveAssetPath(PATH, "http://127.0.0.1:8000/api/v1"), `http://127.0.0.1:8000${PATH}`);
  assert.equal(
    resolveAssetPath(PATH, "https://ledger.example.com/api/v1"),
    `https://ledger.example.com${PATH}`,
  );
});

test("已是绝对地址 / 内联数据 / 本地预览时不动", () => {
  assert.equal(resolveAssetPath("https://cdn.example.com/a.png", "http://127.0.0.1:8000"), "https://cdn.example.com/a.png");
  assert.equal(resolveAssetPath("//cdn.example.com/a.png", "http://127.0.0.1:8000"), "//cdn.example.com/a.png");
  assert.equal(resolveAssetPath("data:image/png;base64,AAAA", "http://127.0.0.1:8000"), "data:image/png;base64,AAAA");
  assert.equal(resolveAssetPath("blob:http://localhost:3000/abc", "http://127.0.0.1:8000"), "blob:http://localhost:3000/abc");
});

test("空值与相对路径", () => {
  assert.equal(resolveAssetPath(null, "http://127.0.0.1:8000"), null);
  assert.equal(resolveAssetPath(undefined, "http://127.0.0.1:8000"), null);
  assert.equal(resolveAssetPath("", "http://127.0.0.1:8000"), null);
  assert.equal(resolveAssetPath("relative/a.png", "http://127.0.0.1:8000"), "relative/a.png");
});