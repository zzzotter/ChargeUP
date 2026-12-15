"""衣橱图片落盘存储（BE-04 / §5.2）。

约定：
- 只接受 jpg / png / webp，按**文件头**判别而不是扩展名，避免改后缀绕过校验；
- 单张上限来自配置（默认 5MB），超限与类型不符都返回字段级 422；
- 文件名取内容 sha256 前 16 位，同一张图重复上传只落一份文件；
- 对外地址形如 `/uploads/wardrobe/2026/12/<hash>.jpg`，由 `StaticFiles` 同源提供，
  前端无需额外域名（部署时把该目录挂在独立命名卷上即可重启不丢）。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app.domain.errors import ValidationError

# 允许的图片类型：不要依赖上传者声明的 content-type
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_JPEG_SIGNATURE = b"\xff\xd8\xff"


@dataclass(frozen=True)
class StoredImage:
    """落盘结果：对外可访问地址 + 内容哈希（复用文件与去重提示都靠它）。"""

    image_url: str
    image_hash: str


def invalid_image_error(reason: str) -> ValidationError:
    """字段级错误：前端按 details.errors[].loc 定位到「商品图」字段。"""
    return ValidationError(
        reason,
        details={"errors": [{"loc": ["body", "file"], "type": "value_error", "msg": reason}]},
    )


def detect_image_extension(data: bytes) -> str | None:
    """按文件头判断图片类型，返回落盘扩展名；不是这三种图片时返回 None。"""
    if data.startswith(_JPEG_SIGNATURE):
        return "jpg"
    if data.startswith(_PNG_SIGNATURE):
        return "png"
    # WebP：RIFF....WEBP
    if len(data) >= 12 and data[0:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


class ImageStore:
    """把上传的图片写到本地目录，并给出同源可访问的 URL。"""

    def __init__(self, root: Path, url_prefix: str, max_bytes: int) -> None:
        self._root = Path(root)
        self._url_prefix = url_prefix.rstrip("/")
        self._max_bytes = max_bytes

    @property
    def root(self) -> Path:
        return self._root

    def save_wardrobe_image(self, data: bytes, *, now: datetime) -> StoredImage:
        if not data:
            raise invalid_image_error("图片文件为空，请重新选择")

        extension = detect_image_extension(data)
        if extension is None:
            raise invalid_image_error("只支持 jpg / png / webp 图片")

        if len(data) > self._max_bytes:
            raise invalid_image_error(f"图片不能超过 {self._max_bytes // (1024 * 1024)}MB")

        digest = hashlib.sha256(data).hexdigest()
        relative = Path("wardrobe") / f"{now:%Y}" / f"{now:%m}" / f"{digest[:16]}.{extension}"
        target = self._root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.write_bytes(data)

        return StoredImage(
            image_url=f"{self._url_prefix}/{relative.as_posix()}",
            image_hash=digest,
        )
