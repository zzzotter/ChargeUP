"""运行配置（从环境变量读取，含默认值）。"""

from __future__ import annotations

import os
from dataclasses import dataclass

try:  # python-dotenv 为可选依赖：未安装时仅支持导出环境变量
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - 依赖缺失时降级
    load_dotenv = None

DEFAULT_DATABASE_URL = "postgresql+psycopg://ledger:ledger@localhost:5432/ledger"


_TRUE_VALUES = {"1", "true", "yes", "on"}
_FALSE_VALUES = {"0", "false", "no", "off"}


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    normalized = raw.strip().lower()
    if normalized in _TRUE_VALUES:
        return True
    if normalized in _FALSE_VALUES:
        return False
    raise ValueError(
        f"环境变量 {name} 必须为布尔值（1/0、true/false、yes/no、on/off），当前值：{raw!r}"
    )


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_list(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    raw = os.getenv(name)
    if not raw:
        return default
    return tuple(item.strip() for item in raw.split(",") if item.strip())


@dataclass(frozen=True)
class Settings:
    database_url: str = DEFAULT_DATABASE_URL
    timezone: str = "Asia/Shanghai"
    api_prefix: str = "/api/v1"
    refund_window_days: int = 7
    warn_bps: int = 8000
    alert_bps: int = 10000
    max_upload_bytes: int = 10 * 1024 * 1024
    # 衣橱图片（BE-04）：落盘目录、对外同源前缀与单张上限（默认 5MB）
    uploads_dir: str = "uploads"
    uploads_url_prefix: str = "/uploads"
    # 兼容旧配置名：显式传入 upload_dir 时同步覆盖 uploads_dir
    upload_dir: str | None = None
    wardrobe_image_max_bytes: int = 5 * 1024 * 1024
    cors_origins: tuple[str, ...] = ("http://localhost:3000", "http://127.0.0.1:3000")
    seed_on_startup: bool = True
    create_schema_on_startup: bool = False
    log_level: str = "INFO"
    api_token: str | None = None
    # 显式确认：未配置令牌时允许绑定容器的 0.0.0.0（仅当外部端口已限制为回环地址）
    allow_insecure_bind: bool = False
    # None = 自动：未配置令牌时开启，配置令牌时关闭；显式布尔值则强制生效（from_env 未设置时保留 None）
    docs_enabled: bool | None = None
    # P2 购买意图 AI 劝阻：密钥只留在服务端，响应中永不回显
    deepseek_api_key: str | None = None
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-chat"
    ai_timeout_seconds: int = 8

    def __post_init__(self) -> None:
        if self.upload_dir is not None:
            object.__setattr__(self, "uploads_dir", self.upload_dir)

    @classmethod
    def from_env(cls) -> Settings:
        if load_dotenv is not None:
            # 显式指定路径，避免 find_dotenv 从调用栈文件所在目录向上查找导致行为不确定；
            # 只补充未导出的变量，不覆盖显式环境变量。
            load_dotenv(dotenv_path=os.getenv("DOTENV_PATH", ".env"), override=False)
        token = os.getenv("API_TOKEN", "").strip()
        docs_raw = (os.getenv("DOCS_ENABLED") or "").strip()
        return cls(
            database_url=os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL),
            timezone=os.getenv("APP_TIMEZONE", "Asia/Shanghai"),
            api_prefix=os.getenv("API_PREFIX", "/api/v1"),
            refund_window_days=_env_int("REFUND_WINDOW_DAYS", 7),
            warn_bps=_env_int("BUDGET_WARN_BPS", 8000),
            alert_bps=_env_int("BUDGET_ALERT_BPS", 10000),
            max_upload_bytes=_env_int("MAX_UPLOAD_BYTES", 10 * 1024 * 1024),
            uploads_dir=os.getenv("UPLOADS_DIR") or os.getenv("UPLOAD_DIR", "uploads"),
            uploads_url_prefix=os.getenv("UPLOADS_URL_PREFIX", "/uploads"),
            wardrobe_image_max_bytes=_env_int("WARDROBE_IMAGE_MAX_BYTES", 5 * 1024 * 1024),
            cors_origins=_env_list(
                "CORS_ORIGINS", ("http://localhost:3000", "http://127.0.0.1:3000")
            ),
            seed_on_startup=_env_bool("SEED_ON_STARTUP", True),
            create_schema_on_startup=_env_bool("CREATE_SCHEMA_ON_STARTUP", False),
            log_level=os.getenv("LOG_LEVEL", "INFO"),
            api_token=token or None,
            allow_insecure_bind=_env_bool("ALLOW_INSECURE_BIND", False),
            # 未设置 DOCS_ENABLED 时保持 None（自动：未配置令牌开启、配置令牌关闭）
            docs_enabled=_env_bool("DOCS_ENABLED", True) if docs_raw else None,
            deepseek_api_key=os.getenv("DEEPSEEK_API_KEY", "").strip() or None,
            deepseek_base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/"),
            deepseek_model=os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
            ai_timeout_seconds=_env_int("AI_TIMEOUT_SECONDS", 8),
        )
