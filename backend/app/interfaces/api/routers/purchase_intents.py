"""P2 购买意图路由：冷静期、决策、相似度与 AI 劝阻。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.application.dto import CreatePurchaseIntentCommand
from app.domain.errors import ModuleDisabledError
from app.interfaces.api.deps import Container, get_container
from app.interfaces.api.schemas import (
    DecisionRequest,
    Page,
    PersuasionRead,
    PersuasionRequest,
    PurchaseIntentCreateRequest,
    PurchaseIntentRead,
    SimilarItemRead,
    intent_to_read,
    persuasion_to_read,
    similar_item_to_read,
)

router = APIRouter(prefix="/purchase-intents", tags=["购买意图"])


def require_intents_module(container: Container = Depends(get_container)) -> None:
    if not container.user_settings.get().module_intents:
        raise ModuleDisabledError("购买意图模块已关闭")


@router.get(
    "",
    response_model=Page[PurchaseIntentRead],
    summary="意图列表",
    dependencies=[Depends(require_intents_module)],
)
def list_intents(
    status: str | None = Query(default=None, description="CREATED|COOLING_DOWN|DECIDED"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100, alias="pageSize"),
    container: Container = Depends(get_container),
) -> Page[PurchaseIntentRead]:
    views, total = container.intents.list(status=status, page=page, page_size=page_size)
    return Page[PurchaseIntentRead](
        items=[intent_to_read(view, container.tz) for view in views],
        page=page,
        page_size=page_size,
        total=total,
    )


@router.post(
    "",
    response_model=PurchaseIntentRead,
    status_code=201,
    summary="新增购买意图",
    dependencies=[Depends(require_intents_module)],
)
def create_intent(
    payload: PurchaseIntentCreateRequest,
    container: Container = Depends(get_container),
) -> PurchaseIntentRead:
    view = container.intents.create(
        CreatePurchaseIntentCommand(
            item_name=payload.item_name,
            price_cents=payload.price,
            image_url=payload.image_url,
            link=payload.link,
            reason=payload.reason,
        )
    )
    return intent_to_read(view, container.tz)


@router.get(
    "/{intent_id}",
    response_model=PurchaseIntentRead,
    summary="意图详情",
    dependencies=[Depends(require_intents_module)],
)
def get_intent(intent_id: int, container: Container = Depends(get_container)) -> PurchaseIntentRead:
    return intent_to_read(container.intents.get(intent_id), container.tz)


@router.post(
    "/{intent_id}/cooling",
    response_model=PurchaseIntentRead,
    summary="进入 48 小时冷静期",
    description="W14 流程需要：CREATED -> COOLING_DOWN；契约表未单列该端点，此处补齐闭环。",
    dependencies=[Depends(require_intents_module)],
)
def start_cooling(
    intent_id: int, container: Container = Depends(get_container)
) -> PurchaseIntentRead:
    return intent_to_read(container.intents.start_cooling(intent_id), container.tz)


@router.post(
    "/{intent_id}/similar",
    response_model=list[SimilarItemRead],
    summary="相似物品粗筛",
    dependencies=[Depends(require_intents_module)],
)
def similar_items(
    intent_id: int, container: Container = Depends(get_container)
) -> list[SimilarItemRead]:
    return [
        similar_item_to_read(view, container.tz)
        for view in container.intents.similar(intent_id)
    ]


@router.post(
    "/{intent_id}/persuasion",
    response_model=PersuasionRead,
    summary="AI 劝阻（8 秒超时降级）",
    dependencies=[Depends(require_intents_module)],
)
def persuade(
    intent_id: int,
    payload: PersuasionRequest | None = None,
    container: Container = Depends(get_container),
) -> PersuasionRead:
    persona = payload.persona.value if payload is not None and payload.persona else None
    return persuasion_to_read(container.intents.persuasion(intent_id, persona))


@router.post(
    "/{intent_id}/decision",
    response_model=PurchaseIntentRead,
    summary="冷静期决策（买下/放弃/一次性延期）",
    dependencies=[Depends(require_intents_module)],
)
def decide(
    intent_id: int,
    payload: DecisionRequest,
    container: Container = Depends(get_container),
) -> PurchaseIntentRead:
    return intent_to_read(
        container.intents.decide(intent_id, payload.decision), container.tz
    )


@router.post(
    "/{intent_id}/defer",
    response_model=PurchaseIntentRead,
    summary="延期 48 小时（仅一次）",
    dependencies=[Depends(require_intents_module)],
)
def defer(
    intent_id: int, container: Container = Depends(get_container)
) -> PurchaseIntentRead:
    return intent_to_read(container.intents.defer(intent_id), container.tz)
