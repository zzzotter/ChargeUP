"""时间工具：系统内部统一使用带时区的 UTC 时间。"""

from __future__ import annotations

from datetime import UTC, datetime

MIN_TRANSACTION_YEAR = 2000


def validate_transaction_time(value: datetime) -> datetime:
    """记账时间校验：必须带时区，且年份在 2000 ~ 当前年后一年内。

    API DTO 与账单解析器（CSV/XLSX）共用同一口径。
    """
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("时间必须包含时区偏移（例如 +08:00）")
    max_year = datetime.now(UTC).year + 1
    if value.year < MIN_TRANSACTION_YEAR or value.year > max_year:
        raise ValueError("交易时间超出合理范围（2000 年至今后一年内）")
    return value


def as_utc(value: datetime) -> datetime:
    """把任意 datetime 规整为 UTC。

    SQLite 不保存时区信息，读出的 naive 值按 UTC 解释。
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def now_utc() -> datetime:
    return datetime.now(UTC)
