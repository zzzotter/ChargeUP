"""BE-04 / §5.2：衣橱图片上传与静态访问。"""

from __future__ import annotations

import hashlib
import io
import shutil
import tempfile
from pathlib import Path
from uuid import uuid4

import pytest
from PIL import Image

BASE = "/api/v1"


@pytest.fixture()
def uploads_dir():
    """每个用例一个独立图片目录，避免写入仓库里的 uploads/。"""
    path = Path(tempfile.gettempdir()) / f"ledger-guard-uploads-{uuid4().hex[:8]}"
    path.mkdir(parents=True, exist_ok=True)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


@pytest.fixture()
def image_client(client_factory, uploads_dir):
    with client_factory(uploads_dir=str(uploads_dir)) as client:
        yield client

# 最小的合法 PNG（1x1，透明）与结构完整的 JPEG / WebP（G1 要求结构校验而不仅是魔数）
PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4"
    "890000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082"
)


def _make_image(fmt: str) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (1, 1), (255, 0, 0)).save(buffer, fmt)
    return buffer.getvalue()


JPEG_1PX = _make_image("JPEG")
WEBP_1PX = _make_image("WEBP")


def upload(client, payload: bytes, filename: str = "item.png", content_type: str = "image/png"):
    return client.post(
        f"{BASE}/wardrobe-items/image",
        files={"file": (filename, payload, content_type)},
    )


def test_upload_png_returns_url_and_hash(image_client):
    response = upload(image_client, PNG_1PX)

    assert response.status_code == 200
    body = response.json()
    assert body["imageUrl"].startswith("/uploads/wardrobe/")
    assert body["imageUrl"].endswith(".png")
    assert body["imageHash"] == hashlib.sha256(PNG_1PX).hexdigest()

    # 同源静态路径可以直接取回原图
    fetched = image_client.get(body["imageUrl"])
    assert fetched.status_code == 200
    assert fetched.content == PNG_1PX
    assert fetched.headers["content-type"] == "image/png"


def test_upload_is_content_addressed(image_client):
    first = upload(image_client, PNG_1PX).json()
    second = upload(image_client, PNG_1PX, filename="another-name.png").json()

    # 同一张图（内容相同）只占一份存储，地址与哈希都稳定
    assert first["imageUrl"] == second["imageUrl"]
    assert first["imageHash"] == second["imageHash"]


def test_upload_accepts_jpeg_and_webp(image_client):
    jpeg = upload(image_client, JPEG_1PX, filename="a.jpg", content_type="image/jpeg")
    webp = upload(image_client, WEBP_1PX, filename="a.webp", content_type="image/webp")

    assert jpeg.status_code == 200
    assert jpeg.json()["imageUrl"].endswith(".jpg")
    assert webp.status_code == 200
    assert webp.json()["imageUrl"].endswith(".webp")


def test_upload_rejects_magic_only_corrupt_images(image_client):
    # 只有 PNG 文件头 + 垃圾数据，Pillow verify/load 失败，必须拒绝落盘（G1）
    bad_png = upload(image_client, b"\x89PNG\r\n\x1a\nGARBAGE", filename="bad.png")
    assert bad_png.status_code == 422
    assert bad_png.json()["code"] == "VALIDATION_ERROR"

    truncated_jpeg = upload(image_client, JPEG_1PX[:20], filename="bad.jpg")
    assert truncated_jpeg.status_code == 422
    truncated_webp = upload(image_client, WEBP_1PX[:20], filename="bad.webp")
    assert truncated_webp.status_code == 422


def test_upload_rejects_non_image(image_client):
    response = upload(image_client, b"merchant,amount\nstarbucks,32.50\n", filename="bill.csv")

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert "jpg" in body["message"]
    # 字段级错误：前端据此定位到图片字段
    assert body["details"]["errors"][0]["loc"] == ["body", "file"]


def test_upload_rejects_spoofed_extension(image_client):
    # 扩展名是 .png，但内容不是图片 → 按文件头拦掉
    response = upload(image_client, b"not really a png", filename="fake.png")

    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_upload_rejects_oversized_image(image_client):
    oversized = PNG_1PX + b"\x00" * (5 * 1024 * 1024)

    response = upload(image_client, oversized)

    assert response.status_code == 422
    body = response.json()
    assert "5MB" in body["message"]
    assert body["code"] == "VALIDATION_ERROR"


def test_upload_rejects_empty_file(image_client):
    response = upload(image_client, b"")

    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_upload_requires_wardrobe_module(image_client):
    image_client.patch(f"{BASE}/settings", json={"modules": {"wardrobe": False}})

    response = upload(image_client, PNG_1PX)

    assert response.status_code == 409
    assert response.json()["code"] == "MODULE_DISABLED"


def test_uploaded_url_can_be_saved_on_item(image_client):
    uploaded = upload(image_client, PNG_1PX).json()

    created = image_client.post(
        f"{BASE}/wardrobe-items",
        json={
            "name": "测试物品",
            "price": 129900,
            "purchasedAt": "2026-11-01T00:00:00+08:00",
            "imageUrl": uploaded["imageUrl"],
            "imageHash": uploaded["imageHash"],
        },
    )

    assert created.status_code == 201
    assert created.json()["imageUrl"] == uploaded["imageUrl"]
    assert created.json()["imageHash"] == uploaded["imageHash"]

    detail = image_client.get(f"{BASE}/wardrobe-items/{created.json()['id']}")
    assert detail.json()["imageUrl"] == uploaded["imageUrl"]
