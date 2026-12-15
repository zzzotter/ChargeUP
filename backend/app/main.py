"""FastAPI 应用装配（六边形架构的「接口层入口」）。"""

from __future__ import annotations

import inspect
import logging
import os
import sys
from collections.abc import Sequence
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import Settings
from app.infrastructure.db import Database
from app.infrastructure.logging import configure_logging
from app.infrastructure.seeding import seed_defaults
from app.interfaces.api.auth import install_docs_guard, install_uploads_guard, require_token
from app.interfaces.api.deps import Container
from app.interfaces.api.errors import install_request_context, register_error_handlers
from app.interfaces.api.routers import (
    alerts,
    budget,
    categories,
    category_rules,
    health,
    imports,
    purchase_intents,
    stats,
    transactions,
    wardrobe,
)
from app.interfaces.api.routers import (
    settings as settings_router,
)

LOGGER = logging.getLogger(__name__)

TAGS_METADATA = [
    {"name": "交易", "description": "账本分页、详情、编辑、软删除/恢复、批量归类与批量软删除"},
    {"name": "分类", "description": "分类 CRUD、停用/启用、分类建议与来源标注"},
    {"name": "分类规则", "description": "关键词规则 CRUD 与干跑测试"},
    {"name": "导入", "description": "CSV 导入、截图候选入账、导入历史与报告"},
    {"name": "统计", "description": "仪表盘概要、月度趋势与分类分布"},
    {"name": "预算", "description": "月度预算与 warn/alert 双阈值"},
    {"name": "预警", "description": "预警事件流与已读标记"},
    {"name": "物品档案", "description": "P1 物品 CRUD、日均成本与图片上传/复用"},
    {"name": "购买意图", "description": "P2 冷静期状态机、决策、相似度与 AI 劝阻"},
    {"name": "设置", "description": "时薪、人设、模块开关与账单起始日"},
    {"name": "系统", "description": "健康检查（免鉴权）"},
]

DESCRIPTION = """
ledger-guard 智能记账与消费干预系统 —— 后端 API（P0 + P1 物品档案 + P2 购买意图 + 设置，
对齐前端《页面清单》§7 契约）。

约定：
- 前缀 `/api/v1`，请求/响应字段一律 lowerCamelCase。
- 金额一律整数「分」，字段名 `amount` / `totalExpense` 等；不接受浮点金额。
- 时间 ISO 8601 必须带时区偏移（如 `2026-11-24T18:20:11+08:00`），年份限制在 2000 ~ 当前年+1。
- 手动创建交易可选带 `Idempotency-Key` 请求头：同键同内容重放返回原记录，同键不同内容返回 409。
- 分页 `page` 从 1 开始，`pageSize` 默认 20（上限 100），响应 `{items,page,pageSize,total}`。
- 排序 `sort=occurredAt,-amount`（前缀 `-` 表示降序）。
- 财务记录只做软删除：`DELETE` 仅写 `deletedAt` 并返回 204；硬删除一律 405 `HARD_DELETE_FORBIDDEN`。
- 错误统一 `{code, message, details}`；重复资源 409 `DUPLICATE_RESOURCE`，参数校验 422 `VALIDATION_ERROR`。
- 设置环境变量 `API_TOKEN` 后，除 `/health*` 外的接口都需要 `Authorization: Bearer <token>`。
- 未配置 `API_TOKEN` 时仅允许绑定回环地址，非回环绑定启动时拒绝（除非 `ALLOW_INSECURE_BIND=1`）。
"""

_PROTECTED_ROUTERS = (
    transactions,
    categories,
    category_rules,
    imports,
    stats,
    budget,
    alerts,
    wardrobe,
    purchase_intents,
    settings_router,
)


_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _configured_bind_host(argv: Sequence[str] | None = None) -> str | None:
    """从 uvicorn 命令行或环境变量推断实际绑定地址，无法判断时返回 None。"""
    args = list(sys.argv[1:] if argv is None else argv)
    host: str | None = None
    for index, arg in enumerate(args):
        if arg == "--host" and index + 1 < len(args):
            host = args[index + 1]
        elif arg.startswith("--host="):
            host = arg.split("=", 1)[1]
    if host is None:
        host = os.getenv("UVICORN_HOST")
    return host.strip() if host else None


def _runtime_bind_host() -> str | None:
    """从 uvicorn 的 LifespanOn/Server 调用栈读取实际绑定地址，覆盖编程式启动。

    `uvicorn.run(app, host="0.0.0.0")` / `Server(Config(app, host=...))` 不会体现在
    sys.argv 或 UVICORN_HOST 中；此时启动栈帧里的 self.config 保存着真实 host/uds。
    """
    frame = inspect.currentframe()
    try:
        current = frame.f_back if frame else None
        while current is not None:
            candidate = current.f_locals.get("self")
            config = getattr(candidate, "config", None)
            if config is not None and hasattr(config, "host") and hasattr(config, "uds"):
                uds = getattr(config, "uds", None)
                if uds:
                    return str(uds)
                host = getattr(config, "host", None)
                if isinstance(host, str):
                    return host
            current = current.f_back
    finally:
        del frame
    return None


def _detected_bind_host() -> str | None:
    return _configured_bind_host() or _runtime_bind_host()


def assert_safe_binding(settings: Settings, host: str | None) -> None:
    """未配置 API_TOKEN 时禁止绑定非回环地址，除非显式设置 ALLOW_INSECURE_BIND。"""
    if settings.api_token or settings.allow_insecure_bind:
        return
    if not host:
        return
    if host.startswith("/"):
        # Unix domain socket 仅本机可达
        return
    normalized = host.strip().strip("[]").lower()
    if not normalized or normalized in _LOOPBACK_HOSTS:
        return
    raise RuntimeError(
        "未配置 API_TOKEN 时禁止绑定非回环地址；请设置 API_TOKEN、改用 --host 127.0.0.1，"
        "或在确认网络隔离后显式设置 ALLOW_INSECURE_BIND=1"
    )


def _docs_enabled(settings: Settings) -> bool:
    """文档策略：显式配置优先；否则「有令牌即关闭」，避免匿名暴露接口字段。"""
    if settings.docs_enabled is not None:
        return settings.docs_enabled
    return not bool(settings.api_token)


def _build_lifespan(settings: Settings, database: Database, docs_enabled: bool):
    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        assert_safe_binding(settings, _detected_bind_host())
        if settings.create_schema_on_startup:
            database.create_schema()
        if settings.seed_on_startup:
            seed_defaults(database.unit_of_work)
        if settings.api_token:
            LOGGER.info(
                "API_TOKEN 已启用：除健康检查外的接口需要 Bearer 令牌；文档 %s",
                "已开启（同样需令牌）" if docs_enabled else "已关闭",
            )
        else:
            LOGGER.warning(
                "未配置 API_TOKEN，接口处于免鉴权模式；请仅绑定 127.0.0.1 或配置令牌后再对外提供服务"
            )
        LOGGER.info("ledger-guard 后端启动完成 timezone=%s", settings.timezone)
        try:
            yield
        finally:
            database.dispose()

    return lifespan


def _install_middleware(app: FastAPI, settings: Settings, docs_enabled: bool) -> None:
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    # 先装文档/上传守卫、再装请求上下文：保证 401 响应也带真实 request id
    install_docs_guard(app, settings.api_token, docs_enabled=docs_enabled)
    install_uploads_guard(app, settings.api_token)
    install_request_context(app)
    register_error_handlers(app)


def _include_routers(app: FastAPI, settings: Settings, upload_root: Path) -> None:
    # 健康检查保持免鉴权，便于编排系统探活
    app.include_router(health.router, prefix=settings.api_prefix)
    for module in _PROTECTED_ROUTERS:
        app.include_router(
            module.router,
            prefix=settings.api_prefix,
            dependencies=[Depends(require_token)],
        )
    # 衣橱图片静态资源：与 API 同源暴露，供 <img> 直接访问；配置令牌时同样需要 Bearer
    app.mount(
        settings.uploads_url_prefix,
        StaticFiles(directory=str(upload_root)),
        name="uploads",
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    configure_logging(getattr(logging, settings.log_level.upper(), logging.INFO))

    database = Database(settings.database_url)
    container = Container(settings, database)
    upload_root = Path(settings.uploads_dir).resolve()
    upload_root.mkdir(parents=True, exist_ok=True)
    docs_enabled = _docs_enabled(settings)

    app = FastAPI(
        title="ledger-guard API",
        version="0.1.0",
        description=DESCRIPTION,
        openapi_tags=TAGS_METADATA,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
        lifespan=_build_lifespan(settings, database, docs_enabled),
    )
    app.state.settings = settings
    app.state.container = container
    _install_middleware(app, settings, docs_enabled)
    _include_routers(app, settings, upload_root)
    return app


app = create_app()
