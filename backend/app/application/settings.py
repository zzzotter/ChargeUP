"""用户设置用例（时薪 / 人设 / 模块开关）。"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from app.domain.entities import UserSettings
from app.domain.enums import Persona
from app.domain.errors import ValidationError
from app.domain.ports.clock import Clock
from app.domain.ports.repositories import UnitOfWork


class _Unset:
    pass


UNSET = _Unset()


class SettingsService:
    def __init__(self, uow_factory: Callable[[], UnitOfWork], clock: Clock) -> None:
        self._uow_factory = uow_factory
        self._clock = clock

    def get(self) -> UserSettings:
        with self._uow_factory() as uow:
            settings = uow.settings.get()
            if settings is not None:
                return settings
            saved = uow.settings.save(UserSettings(updated_at=self._clock.now()))
            uow.commit()
            return saved

    def update(
        self,
        *,
        hourly_rate_cents: int | None | _Unset = UNSET,
        persona: Persona | None = None,
        modules: Mapping[str, bool] | None = None,
        billing_cycle_start_day: int | None = None,
    ) -> UserSettings:
        self._validate_start_day(billing_cycle_start_day)
        settings = self.get()
        with self._uow_factory() as uow:
            current = uow.settings.get() or settings
            self._apply_changes(
                current,
                hourly_rate_cents=hourly_rate_cents,
                persona=persona,
                modules=modules,
                billing_cycle_start_day=billing_cycle_start_day,
            )
            current.updated_at = self._clock.now()
            saved = uow.settings.save(current)
            uow.commit()
        return saved

    @staticmethod
    def _validate_start_day(value: int | None) -> None:
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 28
        ):
            raise ValidationError("账单起始日必须在 1 到 28 之间")

    @staticmethod
    def _apply_changes(
        current: UserSettings,
        *,
        hourly_rate_cents: int | None | _Unset,
        persona: Persona | None,
        modules: Mapping[str, bool] | None,
        billing_cycle_start_day: int | None,
    ) -> None:
        if not isinstance(hourly_rate_cents, _Unset):
            current.hourly_rate_cents = hourly_rate_cents
        if persona is not None:
            current.persona = Persona(persona)
        if modules is not None:
            SettingsService._apply_modules(current, modules)
        if billing_cycle_start_day is not None:
            current.billing_cycle_start_day = billing_cycle_start_day

    @staticmethod
    def _apply_modules(current: UserSettings, modules: Mapping[str, bool]) -> None:
        if "wardrobe" in modules:
            current.module_wardrobe = bool(modules["wardrobe"])
        if "intents" in modules:
            current.module_intents = bool(modules["intents"])
        if "feedback" in modules:
            current.module_feedback = bool(modules["feedback"])
