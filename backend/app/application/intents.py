"""P2 购买意图用例：冷静期状态机、决策、相似度粗筛与 AI 劝阻编排。"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime, tzinfo

from sqlalchemy.orm.exc import StaleDataError

from app.application.ai import PersuasionService
from app.application.dto import (
    CreatePurchaseIntentCommand,
    PersuasionResult,
    PurchaseIntentView,
    SimilarItemView,
)
from app.application.settings import SettingsService
from app.domain.entities import PurchaseIntent, WardrobeItem
from app.domain.enums import Decision, IntentStatus, Persona
from app.domain.errors import ConflictError, NotFoundError, ValidationError
from app.domain.ports.clock import Clock
from app.domain.ports.repositories import UnitOfWork
from app.domain.time import as_utc

_COOLING_HOURS = 48
_SIMILAR_THRESHOLD = 0.3
_NAME_CLEAN = re.compile(r"[\s\-_/·.,，。()（）\[\]【】]+")


class PurchaseIntentService:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        clock: Clock,
        tz: tzinfo,
        settings: SettingsService,
        persuasion: PersuasionService,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._tz = tz
        self._settings = settings
        self._persuasion = persuasion

    # ------------------------------------------------------------------ 查询

    def list(
        self, *, status: str | None = None, page: int = 1, page_size: int = 20
    ) -> tuple[list[PurchaseIntentView], int]:
        parsed = _parse_status(status)
        now = self._clock.now()
        with self._uow_factory() as uow:
            intents, total = uow.intents.list(
                status=parsed, limit=page_size, offset=(page - 1) * page_size
            )
        return [self._to_view(intent, now) for intent in intents], total

    def get(self, intent_id: int) -> PurchaseIntentView:
        now = self._clock.now()
        with self._uow_factory() as uow:
            intent = uow.intents.get(intent_id)
            if intent is None:
                raise NotFoundError("购买意图不存在")
            return self._to_view(intent, now)

    # ------------------------------------------------------------------ 写入

    def create(self, command: CreatePurchaseIntentCommand) -> PurchaseIntentView:
        now = self._clock.now()
        intent = PurchaseIntent(
            item_name=command.item_name,
            price_cents=command.price_cents,
            image_url=command.image_url,
            link=command.link,
            reason=command.reason,
            status=IntentStatus.CREATED,
            created_at=now,
            updated_at=now,
        )
        with self._uow_factory() as uow:
            saved = uow.intents.add(intent)
            uow.commit()
        return self._to_view(saved, now)

    def start_cooling(self, intent_id: int) -> PurchaseIntentView:
        now = self._clock.now()
        try:
            with self._uow_factory() as uow:
                intent = self._require(uow, intent_id)
                intent.start_cooling(now, _COOLING_HOURS)
                saved = uow.intents.update(intent)
                uow.commit()
        except StaleDataError as exc:
            raise ConflictError("购买意图已被并发修改，请刷新后重试") from exc
        return self._to_view(saved, now)

    def defer(self, intent_id: int) -> PurchaseIntentView:
        now = self._clock.now()
        try:
            with self._uow_factory() as uow:
                intent = self._require(uow, intent_id)
                intent.defer(now, _COOLING_HOURS)
                saved = uow.intents.update(intent)
                uow.commit()
        except StaleDataError as exc:
            raise ConflictError("购买意图已被并发修改，请刷新后重试") from exc
        return self._to_view(saved, now)

    def decide(self, intent_id: int, raw_decision: str) -> PurchaseIntentView:
        now = self._clock.now()
        decision = _parse_decision(raw_decision)
        try:
            with self._uow_factory() as uow:
                intent = self._require(uow, intent_id)
                intent.decide(decision, now, _COOLING_HOURS)
                saved = uow.intents.update(intent)
                uow.commit()
        except StaleDataError as exc:
            raise ConflictError("购买意图已被并发修改，请刷新后重试") from exc
        return self._to_view(saved, now)

    # ------------------------------------------------------------------ 相似度

    def similar(self, intent_id: int) -> list[SimilarItemView]:
        now = self._clock.now()
        with self._uow_factory() as uow:
            intent = self._require(uow, intent_id)
            items = uow.wardrobe.list_all()
        matches = [
            _score_item(intent, item, now, self._tz)
            for item in items
        ]
        matches = [match for match in matches if match is not None]
        matches.sort(key=lambda match: match.similarity, reverse=True)
        return matches[:10]

    # ------------------------------------------------------------------ AI 劝阻

    def persuasion(self, intent_id: int, raw_persona: str | None = None) -> PersuasionResult:
        settings = self._settings.get()
        persona = _parse_persona(raw_persona) if raw_persona else settings.persona
        now = self._clock.now()
        with self._uow_factory() as uow:
            intent = self._require(uow, intent_id)
            items = uow.wardrobe.list_all()
        similar = [
            match for match in (_score_item(intent, item, now, self._tz) for item in items) if match
        ]
        similar.sort(key=lambda match: match.similarity, reverse=True)
        return self._persuasion.persuade(
            intent,
            persona,
            hourly_rate_cents=settings.hourly_rate_cents,
            similar=similar[:3],
        )

    # ------------------------------------------------------------------ 内部

    @staticmethod
    def _require(uow: UnitOfWork, intent_id: int) -> PurchaseIntent:
        intent = uow.intents.get(intent_id)
        if intent is None:
            raise NotFoundError("购买意图不存在")
        return intent

    @staticmethod
    def _to_view(intent: PurchaseIntent, now: datetime) -> PurchaseIntentView:
        if intent.status is not IntentStatus.COOLING_DOWN or intent.cooling_ends_at is None:
            return PurchaseIntentView(intent=intent, remaining_seconds=0, expired=False)
        remaining = int((as_utc(intent.cooling_ends_at) - as_utc(now)).total_seconds())
        return PurchaseIntentView(
            intent=intent,
            remaining_seconds=max(0, remaining),
            expired=remaining <= 0,
        )


def _parse_status(raw: str | None) -> IntentStatus | None:
    if raw is None or not raw.strip():
        return None
    try:
        return IntentStatus(raw.strip().upper())
    except ValueError as exc:
        raise ValidationError(f"不支持的状态：{raw}") from exc


def _parse_decision(raw: str) -> Decision:
    try:
        return Decision((raw or "").strip().upper())
    except ValueError as exc:
        raise ValidationError(f"不支持的决策：{raw}") from exc


def _parse_persona(raw: str) -> Persona:
    try:
        return Persona((raw or "").strip().upper())
    except ValueError as exc:
        raise ValidationError(f"不支持的人设：{raw}") from exc


def _score_item(
    intent: PurchaseIntent, item: WardrobeItem, now: datetime, tz: tzinfo
) -> SimilarItemView | None:
    """元数据粗筛：名称字符二元组 Jaccard + 价格接近度。

    CLIP 向量精排尚未接入时，该分数用于「同款不同色」等近似识别；
    后续可在同一接口内用向量结果替换/加权。
    """
    name_score = _name_similarity(intent.item_name, item.name)
    price_score = _price_similarity(intent.price_cents, item.price_cents)
    similarity = round(0.8 * name_score + 0.2 * price_score, 4)
    if similarity < _SIMILAR_THRESHOLD:
        return None
    days = max(1, (now.astimezone(tz).date() - item.purchased_at.astimezone(tz).date()).days)
    return SimilarItemView(
        item_id=item.id or 0,
        name=item.name,
        similarity=similarity,
        daily_cost_cents=item.daily_cost_cents(days),
        purchased_at=item.purchased_at,
        category_id=item.category_id,
    )


def _normalize_name(text: str) -> str:
    return _NAME_CLEAN.sub("", (text or "").casefold())


def _bigrams(text: str) -> set[str]:
    if not text:
        return set()
    if len(text) == 1:
        return {text}
    return {text[index : index + 2] for index in range(len(text) - 1)}


def _name_similarity(left: str, right: str) -> float:
    a, b = _normalize_name(left), _normalize_name(right)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    grams_a, grams_b = _bigrams(a), _bigrams(b)
    union = grams_a | grams_b
    return len(grams_a & grams_b) / len(union) if union else 0.0


def _price_similarity(left: int, right: int) -> float:
    if left <= 0 or right <= 0:
        return 1.0 if left == right else 0.0
    return 1.0 - min(1.0, abs(left - right) / max(left, right))
