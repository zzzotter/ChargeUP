"""图片文件结构校验（G1）。

仅校验文件头魔数不足以判断图片是否可解码：在落盘前用 Pillow `verify()` + `load()`
确认 PNG/JPEG/WebP 结构完整、可正常解码且与文件头类型一致，避免损坏文件入库。
"""

from __future__ import annotations

from io import BytesIO

from PIL import Image

# 允许的图片类型：不要依赖上传者声明的 content-type
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_JPEG_SIGNATURE = b"\xff\xd8\xff"

_FORMATS = {
    "jpg": "JPEG",
    "png": "PNG",
    "webp": "WEBP",
}

# 与 Pillow 默认上限一致，避免超大像素图解码占用过多内存
_MAX_IMAGE_PIXELS = 89_000_000


def detect_signature_extension(data: bytes) -> str | None:
    """仅按文件头魔数判断图片类型，返回 jpg/png/webp；不是这三种图片时返回 None。"""
    if data.startswith(_JPEG_SIGNATURE):
        return "jpg"
    if data.startswith(_PNG_SIGNATURE):
        return "png"
    # WebP：RIFF....WEBP
    if len(data) >= 12 and data[0:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def validated_image_extension(data: bytes) -> str | None:
    """返回结构完整的图片扩展名 jpg/png/webp；魔数正确但损坏/截断时返回 None。"""
    if not data:
        return None
    extension = detect_signature_extension(data)
    if extension is None:
        return None
    expected_format = _FORMATS[extension]
    try:
        with Image.open(BytesIO(data)) as image:
            if image.format != expected_format:
                return None
            width, height = image.size
            if width <= 0 or height <= 0 or width * height > _MAX_IMAGE_PIXELS:
                return None
            image.verify()
        # verify() 之后需要重新打开并完整解码，确保像素数据未被截断/损坏
        with Image.open(BytesIO(data)) as image:
            image.load()
    except Exception:  # noqa: BLE001 - 任何解析/解码失败都视为无效图片
        return None
    return extension
