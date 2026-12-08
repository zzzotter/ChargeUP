"""[TC-P1-20..22] 图片哈希去重（第 13 天）。

契约：POST/PATCH 支持 imageHash；同哈希应复用存储（AC-C-01）。
上传端点属契约缺口 R-13：未配置 --upload-endpoint 时，上传相关用例 skip。
"""

from __future__ import annotations

import pytest

from itlib.contract import ENDPOINTS
from itlib.factories import create_wardrobe
from itlib.http import ApiClient

pytestmark = pytest.mark.p1

HASH = "sha256:deadbeefdeadbeefdeadbeefdeadbeef"


@pytest.mark.p1
def test_same_hash_items_share_storage_reference(api: ApiClient, cleanup, unique):
    """[TC-P1-20] AC-C-01 同哈希：两条物品使用同一 imageHash，若返回 imageUrl 必须一致。"""
    first = create_wardrobe(api, cleanup, name=unique("IT-同图A"), price=29900, image_hash=HASH)
    second = create_wardrobe(api, cleanup, name=unique("IT-同图B"), price=29900, image_hash=HASH)

    assert first["imageHash"] == HASH, "imageHash 未按提交值保存"
    assert second["imageHash"] == HASH
    if "imageUrl" in first or "imageUrl" in second:
        assert first.get("imageUrl") == second.get("imageUrl"), "同哈希未复用图片存储"


@pytest.mark.p1
def test_hash_field_is_preserved_verbatim(api: ApiClient, cleanup, unique):
    """[TC-P1-21] AC-C-01 哈希透传：不得改写/截断 imageHash 文本。"""
    custom = "sha256:" + "a" * 32
    item = create_wardrobe(api, cleanup, name=unique("IT-哈希文本"), price=1000, image_hash=custom)
    assert item["imageHash"] == custom


@pytest.mark.p1
def test_upload_same_image_twice_dedupes(api: ApiClient, cleanup, unique, upload, data):
    """[TC-P1-22] AC-C-01 上传去重：同一图片上传两次应返回同一哈希（需 --upload-endpoint）。"""
    payload = data.load("upload_cases.json")
    import base64

    content = base64.b64decode(payload["valid_png_base64"])

    first = api.upload(
        upload["endpoint"],
        field=upload["field"],
        filename="it-dedupe.png",
        content=content,
        content_type="image/png",
    )
    if first.missing:
        pytest.skip(f"上传端点未实现：{upload['endpoint']}（契约缺口 R-13）")
    assert first.ok, f"合法图片上传失败：{first.status} {first.text[:200]}"
    first_hash = first.json().get("imageHash")
    assert first_hash, "上传响应缺少 imageHash"

    second = api.upload(
        upload["endpoint"],
        field=upload["field"],
        filename="it-dedupe-copy.png",
        content=content,
        content_type="image/png",
    )
    assert second.ok, second.text[:200]
    assert second.json().get("imageHash") == first_hash, "同一图片两次上传返回了不同哈希（未去重）"