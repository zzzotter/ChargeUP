"""P1 物品档案用例：创建、编辑、软删除、日均成本与图片存储复用。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, tzinfo

from app.application.dto import (
    CreateWardrobeItemCommand,
    UpdateWardrobeItemCommand,
    WardrobeItemView,
    WardrobeTimelineEvent,
)
from app.domain.entities import WardrobeItem
from app.domain.errors import NotFoundError, ValidationError
from app.domain.ports.clock import Clock
from app.domain.ports.repositories import UnitOfWork
from app.domain.time import as_utc

_SORT_FIELDS = {"purchasedAt", "dailyCost", "category"}


class WardrobeService:
    def __init__(self, uow_factory: Callable[[], UnitOfWork], clock: Clock, tz: tzinfo) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._tz = tz

    # ------------------------------------------------------------------ 查询

    def list(
        self,
        *,
        q: str | None = None,
        category_id: int | None = None,
        sort: str = "-purchasedAt",
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[WardrobeItemView], int]:
        field, descending = _parse_sort(sort)
        keyword = (q or "").strip().casefold()
        now = self._clock.now()
        with self._uow_factory() as uow:
            items = uow.wardrobe.list_all()
            category_names = {category.id: category.name for category in uow.categories.list()}
            views = [self._to_view(item, now) for item in items]

        if keyword:
            views = [view for view in views if keyword in view.item.name.casefold()]
        if category_id is not None:
            views = [view for view in views if view.item.category_id == category_id]
        views.sort(
            key=lambda view: _sort_key(view, field, category_names), reverse=descending
        )
        total = len(views)
        start = (page - 1) * page_size
        return views[start : start + page_size], total

    def get(self, item_id: int) -> WardrobeItemView:
        with self._uow_factory() as uow:
            item = uow.wardrobe.get(item_id)
            if item is None:
                raise NotFoundError("物品不存在或已删除")
            return self._to_view(item, self._clock.now())

    # ------------------------------------------------------------------ 写入

    def create(self, command: CreateWardrobeItemCommand) -> WardrobeItemView:
        now = self._clock.now()
        with self._uow_factory() as uow:
            self._validate_category(uow, command.category_id)
            image_url = command.image_url
            if command.image_hash:
                # 图片按哈希去重：同哈希已存在时复用其存储地址，不重复落盘
                existing = uow.wardrobe.find_by_image_hash(command.image_hash)
                if existing is not None and not image_url:
                    image_url = existing.image_url
            item = WardrobeItem(
                name=command.name,
                price_cents=command.price_cents,
                purchased_at=command.purchased_at,
                first_worn_at=command.first_worn_at,
                category_id=command.category_id,
                image_hash=command.image_hash,
                image_url=image_url,
                created_at=now,
                updated_at=now,
            )
            saved = uow.wardrobe.add(item)
            uow.commit()
        return self._to_view(saved, now)

    def update(self, item_id: int, command: UpdateWardrobeItemCommand) -> WardrobeItemView:
        now = self._clock.now()
        with self._uow_factory() as uow:
            item = uow.wardrobe.get(item_id)
            if item is None:
                raise NotFoundError("物品不存在或已删除")
            if command.name is not None:
                item.name = command.name
            if command.price_cents is not None:
                item.price_cents = command.price_cents
            if command.purchased_at is not None:
                item.purchased_at = command.purchased_at
            if command.clear_first_worn:
                item.first_worn_at = None
            elif command.first_worn_at is not None:
                item.first_worn_at = command.first_worn_at
            if command.clear_category:
                item.category_id = None
            elif command.category_id is not None:
                self._validate_category(uow, command.category_id)
                item.category_id = command.category_id
            if command.image_hash is not None:
                item.image_hash = command.image_hash
            if command.image_url is not None:
                item.image_url = command.image_url
            # 重新执行领域校验，避免绕过名称/金额/URL 约束
            validated = WardrobeItem(
                id=item.id,
                name=item.name,
                price_cents=item.price_cents,
                purchased_at=item.purchased_at,
                first_worn_at=item.first_worn_at,
                category_id=item.category_id,
                image_hash=item.image_hash,
                image_url=item.image_url,
                deleted_at=item.deleted_at,
                created_at=item.created_at,
                updated_at=now,
            )
            saved = uow.wardrobe.update(validated)
            uow.commit()
        return self._to_view(saved, now)

    def delete(self, item_id: int) -> None:
        now = self._clock.now()
        with self._uow_factory() as uow:
            item = uow.wardrobe.get(item_id)
            if item is None:
                raise NotFoundError("物品不存在或已删除")
            item.soft_delete(now)
            item.updated_at = now
            uow.wardrobe.update(item)
            uow.commit()

    # ------------------------------------------------------------------ 内部

    @staticmethod
    def _validate_category(uow: UnitOfWork, category_id: int | None) -> None:
        if category_id is not None and uow.categories.get(category_id) is None:
            raise ValidationError("分类不存在")

    def _to_view(self, item: WardrobeItem, now: datetime) -> WardrobeItemView:
        days_since = _days_since(item.first_worn_at, now, self._tz)
        timeline: list[WardrobeTimelineEvent] = [
            WardrobeTimelineEvent(at=item.purchased_at, label="购入")
        ]
        if item.first_worn_at is not None:
            timeline.append(WardrobeTimelineEvent(at=item.first_worn_at, label="首次穿着"))
        timeline.sort(key=lambda event: event.at)
        return WardrobeItemView(
            item=item,
            days_since=days_since,
            daily_cost_cents=item.daily_cost_cents(days_since),
            timeline=tuple(timeline),
        )


def _parse_sort(raw: str) -> tuple[str, bool]:
    value = (raw or "").strip()
    descending = value.startswith("-")
    field = value[1:] if descending else value
    if field not in _SORT_FIELDS:
        raise ValidationError(f"不支持的排序字段：{field}")
    return field, descending


def _sort_key(view: WardrobeItemView, field: str, category_names: dict[int, str]):
    if field == "dailyCost":
        return view.daily_cost_cents
    if field == "category":
        # 按分类名称排序，未分类排在最后
        category_id = view.item.category_id
        return (
            category_id is None,
            category_names.get(category_id or 0, "").casefold(),
        )
    return as_utc(view.item.purchased_at)


def _days_since(first_worn_at: datetime | None, now: datetime, tz: tzinfo) -> int:
    """未填写首次穿着日期时按已穿 1 天计算；未来日期同样兜底为 1。"""
    if first_worn_at is None:
        return 1
    delta = now.astimezone(tz).date() - first_worn_at.astimezone(tz).date()
    return max(1, delta.days)
