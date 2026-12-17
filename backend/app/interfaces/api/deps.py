"""应用容器与 FastAPI 依赖。"""

from __future__ import annotations

import logging
from datetime import tzinfo
from pathlib import Path

from fastapi import Request

from app.application.ai import AiConfig, PersuasionService
from app.application.budgets import BudgetService
from app.application.categories import CategoryService
from app.application.imports import ImportService
from app.application.intents import PurchaseIntentService
from app.application.periods import period_of, resolve_timezone
from app.application.settings import SettingsService
from app.application.statistics import StatisticsService
from app.application.transactions import TransactionService
from app.application.wardrobe import WardrobeService
from app.config import Settings
from app.infrastructure.clock import SystemClock
from app.infrastructure.db import Database
from app.infrastructure.image_store import ImageStore

LOGGER = logging.getLogger(__name__)


class Container:
    """按请求装配用例服务；仓储/会话由 UnitOfWork 管理生命周期。"""

    def __init__(self, settings: Settings, database: Database) -> None:
        self.settings = settings
        self.database = database
        self.tz: tzinfo = resolve_timezone(settings.timezone, LOGGER)
        self.tz_effective = str(self.tz)
        self.tz_fallback = self.tz_effective != settings.timezone
        self.clock = SystemClock()
        uow_factory = database.unit_of_work
        self.image_store = ImageStore(
            Path(settings.uploads_dir),
            settings.uploads_url_prefix,
            settings.wardrobe_image_max_bytes,
        )

        # 设置/统计先装配：账期口径（账单起始日）由设置决定，后面几个服务都依赖它
        self.user_settings = SettingsService(uow_factory, self.clock)

        def start_day() -> int:
            """账单起始日（BE-06）：每次调用现取，改了设置立即生效。"""
            return self.user_settings.get().billing_cycle_start_day

        self.statistics = StatisticsService(
            uow_factory,
            self.tz,
            self.clock,
            settings.refund_window_days,
            start_day=start_day,
        )
        self.budgets = BudgetService(
            uow_factory,
            self.clock,
            self.statistics,
            settings.warn_bps,
            settings.alert_bps,
        )
        self.transactions = TransactionService(
            uow_factory,
            self.clock,
            self.tz,
            on_change=(self.budgets.ensure_events,),
            start_day=start_day,
            refund_window_days=settings.refund_window_days,
        )
        self.imports = ImportService(
            uow_factory,
            self.clock,
            self.tz,
            on_change=(self.budgets.ensure_events,),
            transactions=self.transactions,
            refund_window_days=settings.refund_window_days,
            start_day=start_day,
        )
        self.categories = CategoryService(uow_factory)
        self.wardrobe = WardrobeService(
            uow_factory,
            self.clock,
            self.tz,
            upload_dir=settings.uploads_dir,
            image_max_bytes=settings.wardrobe_image_max_bytes,
        )
        self.intents = PurchaseIntentService(
            uow_factory,
            self.clock,
            self.tz,
            self.user_settings,
            PersuasionService(
                AiConfig(
                    api_key=settings.deepseek_api_key,
                    base_url=settings.deepseek_base_url,
                    model=settings.deepseek_model,
                    timeout_seconds=settings.ai_timeout_seconds,
                )
            ),
        )

    def period_start_day(self) -> int:
        """当前账单起始日（1–28，默认 1 = 自然月）。"""
        return self.user_settings.get().billing_cycle_start_day

    def current_period(self) -> str:
        """按账单起始日判断「现在属于哪个账期」。"""
        return period_of(self.clock.now(), self.tz, self.period_start_day())


def get_container(request: Request) -> Container:
    container = getattr(request.app.state, "container", None)
    if container is None:  # pragma: no cover - 装配错误
        raise RuntimeError("应用容器未初始化")
    return container
