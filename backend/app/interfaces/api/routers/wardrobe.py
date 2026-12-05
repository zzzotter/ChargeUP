"""P1 物品档案路由。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.application.dto import CreateWardrobeItemCommand, UpdateWardrobeItemCommand
from app.domain.errors import ModuleDisabledError
from app.interfaces.api.deps import Container, get_container
from app.interfaces.api.schemas import (
    Page,
    WardrobeItemCreateRequest,
    WardrobeItemRead,
    WardrobeItemUpdateRequest,
    wardrobe_item_to_read,
)

router = APIRouter(prefix="/wardrobe-items", tags=["物品档案"])


def require_wardrobe_module(container: Container = Depends(get_container)) -> None:
    if not container.user_settings.get().module_wardrobe:
        raise ModuleDisabledError("物品档案模块已关闭")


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
