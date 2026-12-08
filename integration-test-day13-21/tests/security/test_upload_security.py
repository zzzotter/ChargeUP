"""[TC-SEC-01..06] 图片上传安全（AC-E-06 / TD-K-05 / TD-K-09）。

上传端点属契约缺口 R-13：未配置 --upload-endpoint 时整组 skip。
断言：非法格式/超大文件必须拒识；合法图片可上传；同一图片哈希去重。
"""

from __future__ import annotations

import base64

import pytest

from itlib.http import ApiClient

pytestmark = pytest.mark.security


def _upload(api: ApiClient, upload, *, filename: str, content: bytes, content_type: str):
    return api.upload(
        upload["endpoint"],
        field=upload["field"],
        filename=filename,
        content=content,
        content_type=content_type,
    )


@pytest.mark.security
@pytest.mark.parametrize(
    "case",
    [
        pytest.param("k05_exe_as_png", id="exe-as-png"),
        pytest.param("k05_pdf_as_image", id="pdf-as-image"),
        pytest.param("k05_double_extension", id="php-as-png"),
    ],
)
def test_rejects_dangerous_file_types(api: ApiClient, upload, data, case):
    """[TC-SEC-01] AC-E-06 上传类型：可执行/文档/脚本伪装图片必须拒识。"""
    payload = data.load("upload_cases.json")
    item = next(entry for entry in payload["cases"] if entry["case"] == case)
    response = _upload(
        api,
        upload,
        filename=item["filename"],
        content=item["payload"].encode(),
        content_type=item["content_type"],
    )
    if response.missing:
        pytest.skip(f"上传端点未实现：{upload['endpoint']}（契约缺口 R-13）")
    assert 400 <= response.status < 500, (
        f"{item['filename']} 应被拒识（4xx），实际 {response.status}：{response.text[:200]}"
    )


@pytest.mark.security
def test_rejects_path_traversal_filename(api: ApiClient, upload, data):
    """[TC-SEC-02] AC-E-06 / TD-K-05 路径穿越：../../ 文件名不得写到目录外。"""
    item = next(entry for entry in data.load("upload_cases.json")["cases"] if entry["case"] == "k05_traversal_name")
    response = _upload(
        api, upload, filename=item["filename"], content=item["payload"].encode(), content_type="image/png"
    )
    if response.missing:
        pytest.skip(f"上传端点未实现：{upload['endpoint']}（契约缺口 R-13）")

    if 200 <= response.status < 300:
        body = response.json()
        stored = str(body.get("imageUrl") or body.get("filename") or "")
        assert ".." not in stored and not stored.startswith("/"), f"路径未规范化，可能被穿越：{stored!r}"
    else:
        assert 400 <= response.status < 500, f"应 4xx 拒识，实际 {response.status}"


@pytest.mark.security
def test_rejects_oversize_file(api: ApiClient, upload, data):
    """[TC-SEC-03] AC-E-06 / TD-K-09 超大文件：超过 5MB 必须拒识（413 或 422）。"""
    payload = data.load("upload_cases.json")
    oversize = payload["max_bytes"] + 1024
    content = b"\x89PNG\r\n\x1a\n" + b"\x00" * oversize
    response = _upload(api, upload, filename="huge.png", content=content, content_type="image/png")
    if response.missing:
        pytest.skip(f"上传端点未实现：{upload['endpoint']}（契约缺口 R-13）")
    assert response.status in (413, 422), f"超大文件应被拒识（413/422），实际 {response.status}"


@pytest.mark.security
def test_accepts_valid_png_and_returns_hash(api: ApiClient, upload, data):
    """[TC-SEC-04] AC-E-06 合法上传：PNG 可上传且返回 imageHash。"""
    png = base64.b64decode(data.load("upload_cases.json")["valid_png_base64"])
    response = _upload(api, upload, filename="valid.png", content=png, content_type="image/png")
    if response.missing:
        pytest.skip(f"上传端点未实现：{upload['endpoint']}（契约缺口 R-13）")
    assert response.ok, f"合法 PNG 被拒：{response.status} {response.text[:200]}"
    assert response.json().get("imageHash"), "上传响应缺少 imageHash"


@pytest.mark.security
def test_same_file_same_hash(api: ApiClient, upload, data):
    """[TC-SEC-05] AC-E-06 哈希去重：同一文件两次上传哈希一致。"""
    png = base64.b64decode(data.load("upload_cases.json")["valid_png_base64"])
    first = _upload(api, upload, filename="a.png", content=png, content_type="image/png")
    second = _upload(api, upload, filename="b.png", content=png, content_type="image/png")
    if first.missing or second.missing:
        pytest.skip(f"上传端点未实现：{upload['endpoint']}（契约缺口 R-13）")
    assert first.ok and second.ok
    assert first.json()["imageHash"] == second.json()["imageHash"]


@pytest.mark.security
def test_missing_file_field_rejected(api: ApiClient, upload):
    """[TC-SEC-06] AC-E-06 参数校验：缺少文件字段必须 4xx，不得 500。"""
    response = api.post(upload["endpoint"], data={})
    if response.missing:
        pytest.skip(f"上传端点未实现：{upload['endpoint']}（契约缺口 R-13）")
    assert 400 <= response.status < 500, f"缺文件应 4xx，实际 {response.status}：{response.text[:200]}"