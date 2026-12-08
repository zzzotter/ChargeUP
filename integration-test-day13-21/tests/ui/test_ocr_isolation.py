"""[TC-UI-01..04] 截图 OCR 本地隔离（AC-E-07 / 第 19 天）。

可自动化部分：
1) 服务端不得存在 OCR 端点；
2) 截图候选入账只接受结构化 JSON，不接受图片二进制（multipart）；
3) 前端源码中 OCR 不得把图片发往服务端；
4) 若前端尚未实现 OCR，明确 skip（人工清单见 docs/04）。
"""

from __future__ import annotations

import base64
import re

import pytest

from itlib.http import ApiClient

pytestmark = pytest.mark.ui


def _path_in_openapi(api: ApiClient, needle: str) -> list[str]:
    response = api.root_get("/openapi.json")
    if response.missing:
        pytest.skip("OpenAPI 未开启（DOCS_ENABLED=false）")
    paths = response.json().get("paths", {})
    return [path for path in paths if needle in path]


@pytest.mark.ui
def test_no_ocr_endpoint_on_server(api: ApiClient, data):
    """[TC-UI-01] AC-E-07 OCR 隔离：服务端不得暴露 OCR 路径。"""
    forbidden = data.load("ocr_cases.json")["forbidden_server_paths"]
    for needle in forbidden:
        hits = _path_in_openapi(api, needle)
        assert not hits, f"服务端暴露了 OCR 路径 {hits}（截图 OCR 必须在浏览器本地处理）"


@pytest.mark.ui
def test_screenshot_candidates_rejects_binary_image(api: ApiClient, data):
    """[TC-UI-02] AC-E-07 OCR 隔离：截图候选入账不得接受图片二进制。"""
    png = base64.b64decode(data.load("upload_cases.json")["valid_png_base64"])
    response = api.upload(
        "/imports/screenshot-candidates",
        field="file",
        filename="shot.png",
        content=png,
        content_type="image/png",
    )
    if response.missing:
        pytest.skip("截图候选接口未实现")
    assert response.status in (415, 422), (
        f"截图候选接口应只接受 JSON rows（415/422），实际 {response.status}：{response.text[:200]}"
    )


@pytest.mark.ui
def test_screenshot_candidates_does_not_echo_image_payload(api: ApiClient, data):
    """[TC-UI-03] AC-E-07 OCR 隔离：即使请求体夹带 base64 图片，响应也不得回显/落库。"""
    png_b64 = data.load("upload_cases.json")["valid_png_base64"]
    response = api.post(
        "/imports/screenshot-candidates",
        json={"rows": [], "skippedClientIds": [], "imageBase64": png_b64},
    )
    if response.missing:
        pytest.skip("截图候选接口未实现")
    assert response.text.find(png_b64[:40]) == -1, "响应回显了图片内容（可能被上传到服务端）"


@pytest.mark.ui
def test_web_ocr_has_no_server_upload(web_dir):
    """[TC-UI-04] AC-E-07 OCR 隔离：前端 OCR 代码不得请求 /ocr 类服务端路径。"""
    ocr_marker = re.compile(r"tesseract|paddleocr|paddle-ocr|ocr", re.IGNORECASE)
    server_call = re.compile(r"(fetch|axios)\s*\([^)]*['\"`][^'\"`]*(ocr|/imports/screenshot)", re.IGNORECASE)

    ocr_files = []
    offenders = []
    for path in web_dir.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in {".ts", ".tsx", ".js", ".jsx"}:
            continue
        if any(part in {"node_modules", ".next"} for part in path.parts):
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if ocr_marker.search(text):
            ocr_files.append(path)
            if server_call.search(text):
                offenders.append(str(path))

    if not ocr_files:
        pytest.skip("前端尚未实现截图 OCR（AC-E-07 属第 19 天 UI 项，见 docs/04 人工清单）")
    assert not offenders, f"OCR 相关代码疑似向服务端发送截图：{offenders}"