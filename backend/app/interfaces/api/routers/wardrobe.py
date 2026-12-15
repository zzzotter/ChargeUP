"""P1 物品档案路由。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from starlette.concurrency import run_in_threadpool

from app.application.dto import CreateWardrobeItemCommand, UpdateWardrobeItemCommand
from app.domain.errors import ModuleDisabledError, ValidationError
from app.interfaces.api.deps import Container, get_container
from app.interfaces.api.schemas import (
    Page,
    WardrobeImageUploadRead,
    WardrobeItemCreateRequest,
    WardrobeItemRead,
    WardrobeItemUpdateRequest,
    wardrobe_item_to_read,
)

router = APIRouter(prefix="/wardrobe-items", tags=["物品档案"])

_IMAGE_CHUNK_SIZE = 256 * 1024
_ALLOWED_IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")


def require_wardrobe_module(container: Container = Depends(get_container)) -> None:
    if not container.user_settings.get().module_wardrobe:
        raise ModuleDisabledError("物品档案模块已关闭")


def _field_error(message: str) -> ValidationError:
    """返回带字段定位的错误详情，便于前端在文件字段上展示。"""
    return ValidationError(
        message,
        details={
            "errors": [
                {"loc": ["body", "file"], "type": "value_error", "msg": message}
            ]
        },
    )


async def _read_limited(file: UploadFile, limit: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(_IMAGE_CHUNK_SIZE)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise _field_error(f"图片超过大小限制（{limit / (1024 * 1024):g}MB）")
        chunks.append(chunk)
    return b"".join(chunks)


@router.get(
    "",
    response_model=Page[WardrobeItemRead],
    summary="物品列表",
    dependencies=[Depends(require_wardrobe_module)],
)
def list_items(
    q: str | None = Query(default=None, max_length=255),
    category_id: int | None = Query(default=None, alias="categoryId"),
    sort: str = Query(default="-purchasedAt", description="purchasedAt|dailyCost|category，- 前缀降序"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100, alias="pageSize"),
    container: Container = Depends(get_container),
) -> Page[WardrobeItemRead]:
    views, total = container.wardrobe.list(
        q=q, category_id=category_id, sort=sort, page=page, page_size=page_size
    )
    return Page[WardrobeItemRead](
        items=[wardrobe_item_to_read(view, container.tz) for view in views],
        page=page,
        page_size=page_size,
        total=total,
    )


@router.post(
    "/image",
    response_model=WardrobeImageUploadRead,
    summary="上传物品图片（jpg/jpeg/png/webp，≤5MB）",
    dependencies=[Depends(require_wardrobe_module)],
)
async def upload_item_image(
    request: Request,
    file: UploadFile = File(..., description="物品图片文件"),
    container: Container = Depends(get_container),
) -> WardrobeImageUploadRead:
    filename = (file.filename or "").strip()
    if not filename.lower().endswith(_ALLOWED_IMAGE_EXTENSIONS):
        raise _field_error("仅支持 jpg、jpeg、png、webp 格式的图片")
    limit = container.settings.wardrobe_image_max_bytes
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit + 64 * 1024:
        # multipart 边界与表头会带来少量开销，仅拦截明显超限请求
        raise _field_error(f"图片超过大小限制（{limit / (1024 * 1024):g}MB）")
    content = await _read_limited(file, limit)
    if not content:
        raise _field_error("图片内容为空")
    try:
        result = await run_in_threadpool(container.wardrobe.upload_image, filename, content)
    except ValidationError as exc:
        raise _field_error(exc.message) from exc
    return WardrobeImageUploadRead(image_url=result.image_url, image_hash=result.image_hash)


@router.post(
    "",
    response_model=WardrobeItemRead,
    status_code=201,
    summary="新增物品",
    dependencies=[Depends(require_wardrobe_module)],
)
def create_item(
    payload: WardrobeItemCreateRequest,
    container: Container = Depends(get_container),
) -> WardrobeItemRead:
    view = container.wardrobe.create(
        CreateWardrobeItemCommand(
            name=payload.name,
            price_cents=payload.price,
            purchased_at=payload.purchased_at,
            first_worn_at=payload.first_worn_at,
            category_id=payload.category_id,
            image_hash=payload.image_hash,
            image_url=payload.image_url,
        )
    )
    return wardrobe_item_to_read(view, container.tz)


@router.get(
    "/{item_id}",
    response_model=WardrobeItemRead,
    summary="物品详情（含日均成本与时间线）",
    dependencies=[Depends(require_wardrobe_module)],
)
def get_item(item_id: int, container: Container = Depends(get_container)) -> WardrobeItemRead:
    return wardrobe_item_to_read(container.wardrobe.get(item_id), container.tz)


@router.patch(
    "/{item_id}",
    response_model=WardrobeItemRead,
    summary="编辑物品",
    dependencies=[Depends(require_wardrobe_module)],
)
def update_item(
    item_id: int,
    payload: WardrobeItemUpdateRequest,
    container: Container = Depends(get_container),
) -> WardrobeItemRead:
    view = container.wardrobe.update(
        item_id,
        UpdateWardrobeItemCommand(
            name=payload.name,
            price_cents=payload.price,
            purchased_at=payload.purchased_at,
            first_worn_at=payload.first_worn_at,
            clear_first_worn=payload.clears_first_worn,
            category_id=payload.category_id,
            clear_category=payload.clears_category,
            image_hash=payload.image_hash,
            image_url=payload.image_url,
        ),
    )
    return wardrobe_item_to_read(view, container.tz)


@router.delete(
    "/{item_id}",
    status_code=204,
    summary="移入回收（软删除）",
    dependencies=[Depends(require_wardrobe_module)],
)
def delete_item(item_id: int, container: Container = Depends(get_container)) -> None:
    container.wardrobe.delete(item_id)
