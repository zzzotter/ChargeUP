"""设置路由：时薪 / 人设 / 模块开关。"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.application.settings import UNSET
from app.domain.entities import UserSettings
from app.interfaces.api.deps import Container, get_container
from app.interfaces.api.schemas import (
    ModulesRead,
    SettingsRead,
    SettingsUpdateRead,
    SettingsUpdateRequest,
)

router = APIRouter(prefix="/settings", tags=["设置"])

_BILLING_CYCLE_CHANGE_NOTICE = (
    "修改账期起始日后，历史流水、统计、趋势与预算归属都会按新起始日重新划分；"
    "已生成的预警事件不会自动重算。"
)


def _to_read(settings: UserSettings) -> SettingsRead:
    return SettingsRead(
        hourly_rate=settings.hourly_rate_cents,
        persona=settings.persona,
        modules=ModulesRead(**settings.modules()),
        billing_cycle_start_day=settings.billing_cycle_start_day,
    )


def _to_update_read(settings: UserSettings, notice: str | None) -> SettingsUpdateRead:
    return SettingsUpdateRead(
        hourly_rate=settings.hourly_rate_cents,
        persona=settings.persona,
        modules=ModulesRead(**settings.modules()),
        billing_cycle_start_day=settings.billing_cycle_start_day,
        billing_cycle_notice=notice,
    )


@router.get("", response_model=SettingsRead, summary="读取设置")
def get_settings(container: Container = Depends(get_container)) -> SettingsRead:
    return _to_read(container.user_settings.get())


@router.patch("", response_model=SettingsUpdateRead, summary="保存设置")
def update_settings(
    payload: SettingsUpdateRequest,
    container: Container = Depends(get_container),
) -> SettingsUpdateRead:
    previous_start_day = container.user_settings.get().billing_cycle_start_day
    modules = None
    if payload.modules is not None:
        modules = {
            key: value
            for key, value in payload.modules.model_dump(exclude_none=True).items()
        }
    saved = container.user_settings.update(
        hourly_rate_cents=payload.hourly_rate if payload.sets_hourly_rate else UNSET,
        persona=payload.persona,
        modules=modules,
        billing_cycle_start_day=payload.billing_cycle_start_day,
    )
    notice = None
    if (
        payload.billing_cycle_start_day is not None
        and saved.billing_cycle_start_day != previous_start_day
    ):
        notice = _BILLING_CYCLE_CHANGE_NOTICE
    return _to_update_read(saved, notice)
