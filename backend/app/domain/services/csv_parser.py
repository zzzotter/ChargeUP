"""微信/支付宝账单解析器（纯领域逻辑，独立于入库 API）。

支持两种导出格式：
- 支付宝 .csv（GBK/GB18030）与微信 .csv；
- 微信/支付宝 .xlsx（按文件头 zip 魔数识别，不依赖扩展名）。

覆盖 SRS F-P0-01 的坏账单要求：
- 跳过头部非数据行（支付宝 24 行、微信 16 行由「表头识别」自适应处理，不写死行号）；
- GBK / GB18030 编码与特殊符号清洗；
- 空行、缺列、乱码、金额/时间异常均不崩溃，转成可展示的拒识记录。
"""

from __future__ import annotations

import csv
import io
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.domain.enums import Direction, ImportRowStatus, Source
from app.domain.money import InvalidAmountError, parse_amount_to_cents
from app.domain.redaction import redact_text
from app.domain.services.categorization import normalize_text
from app.domain.services.refunds import is_derived_refund_order_id
from app.domain.time import as_utc, validate_transaction_time

MAX_ISSUES = 50
_ENCODINGS = ("utf-8-sig", "gb18030")


def normalize_header(value: str | None) -> str:
    if not value:
        return ""
    text = unicodedata.normalize("NFKC", str(value))
    text = text.replace("\ufeff", "").replace('"', "").replace("'", "")
    return "".join(text.split()).lower()


# 别名按优先级排列（越靠前越优先）
_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("occurred_at", ("交易时间", "交易创建时间", "付款时间", "支付时间", "时间")),
    ("amount", ("金额(元)", "金额", "发生金额", "金额元")),
    ("merchant", ("交易对方", "商户全称", "对方", "交易对象")),
    ("description", ("商品", "商品说明", "商品名称", "备注")),
    ("direction", ("收/支", "收支", "资金流向", "收支类型")),
    ("external_id", ("交易单号", "交易号", "交易订单号", "订单号")),
    ("trade_type", ("交易类型", "交易分类", "类型")),
    ("status", ("交易状态", "当前状态", "状态")),
)

_TIME_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%dT%H:%M:%S",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%Y年%m月%d日 %H:%M:%S",
    "%Y年%m月%d日 %H:%M",
    "%Y年%m月%d日",
)

_SEPARATOR_CHARS = set("-—=_ 　\t*")
_FOOTER_MARKERS = ("导出时间", "共", "笔记录", "注：", "说明：", "以上")


@dataclass(frozen=True)
class ParsedRow:
    occurred_at: datetime  # UTC
    amount_cents: int  # 非负
    direction: Direction
    merchant: str
    external_id: str
    note: str = ""
    status: str = ""  # 原始交易状态文本（支付宝交易状态 / 微信当前状态）


@dataclass(frozen=True)
class ParseIssue:
    line_no: int
    status: ImportRowStatus
    detail: str
    raw: str  # 已脱敏


@dataclass(frozen=True)
class ParseResult:
    source: Source
    encoding: str
    rows: tuple[ParsedRow, ...]
    issues: tuple[ParseIssue, ...]
    skipped_lines: int
    header_fields: tuple[str, ...]
    total_rows: int = 0
    rejected_total: int = 0
    warnings: tuple[str, ...] = ()

    @property
    def issues_truncated(self) -> bool:
        """拒识明细是否因 MAX_ISSUES 被截断（total 仍为真实值）。"""
        return self.rejected_total > len(self.issues)


def decode_csv(content: bytes) -> tuple[str, str]:
    """解码字节流，返回 (文本, 实际编码)。

    严格解码失败后退化为 gb18030(errors="replace")：国内账单以 GBK 系编码为主，
    这样单个非法字节只会污染所在行（由逐行校验拒识），不会导致整单表头不可识别。
    """
    if content.startswith(b"\xff\xfe") or content.startswith(b"\xfe\xff"):
        try:
            return content.decode("utf-16"), "utf-16"
        except UnicodeDecodeError:  # pragma: no cover
            pass
    for encoding in _ENCODINGS:
        try:
            text = content.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
        if "\ufffd" not in text:
            return text, encoding
    try:
        tolerant = content.decode("gb18030", errors="replace")
    except LookupError:  # pragma: no cover - gb18030 内置于 CPython
        tolerant = ""
    # 少量替换字符说明只有个别字节损坏，仍按 GBK 系账单处理；
    # 大面积替换则更可能是 UTF-8 被误判，退回 UTF-8 容错。
    if tolerant and tolerant.count("\ufffd") <= max(1, len(tolerant) // 200):
        return tolerant, "gb18030(replace)"
    return content.decode("utf-8", errors="replace"), "utf-8(replace)"


def detect_source(text: str, default: Source = Source.ALIPAY) -> Source:
    head = "\n".join(text.splitlines()[:40])
    if "支付宝" in head:
        return Source.ALIPAY
    if "微信" in head:
        return Source.WECHAT
    if "微信支付账单" in text:
        return Source.WECHAT
    return default


def _match_header(cells: Sequence[str]) -> dict[str, int] | None:
    normalized = [normalize_header(cell) for cell in cells]
    mapping: dict[str, int] = {}
    for field, aliases in _ALIASES:
        for alias in aliases:
            key = normalize_header(alias)
            if key in normalized:
                mapping[field] = normalized.index(key)
                break
    if "occurred_at" in mapping and "amount" in mapping:
        return mapping
    return None


def _cell(row: Sequence[str], index: int | None) -> str:
    """取单元格并规整空白：保留日期与时间之间的单个空格。"""
    if index is None or index >= len(row):
        return ""
    return " ".join(row[index].replace("\u3000", " ").split())


# CSV 公式注入前缀（D-06）：落库前统一转义为纯文本，避免后续导出被表格软件执行
_FORMULA_PREFIXES = ("=", "+", "-", "@")


def sanitize_cell_text(value: str) -> str:
    """把以 = + - @ 开头的文本前置单引号，保留原文可读性。"""
    text = (value or "").strip()
    if text and text[0] in _FORMULA_PREFIXES:
        return f"'{text}"
    return text


def _add_issue(
    issues: list[ParseIssue],
    line_no: int,
    status: ImportRowStatus,
    detail: str,
    raw: str,
) -> None:
    if len(issues) < MAX_ISSUES:
        issues.append(ParseIssue(line_no, status, detail, redact_text(raw)))


def _is_noise_line(row: Sequence[str]) -> bool:
    cells = [cell for cell in row if cell.strip()]
    if not cells:
        return True
    joined = "".join(cells).strip()
    if joined and set(joined) <= _SEPARATOR_CHARS:
        return True
    if len(cells) <= 2 and any(marker in joined for marker in _FOOTER_MARKERS):
        return True
    return False


def _parse_time(raw: str, tzinfo: ZoneInfo) -> datetime:
    text = " ".join((raw or "").split())
    for fmt in _TIME_FORMATS:
        try:
            moment = datetime.strptime(text, fmt).replace(tzinfo=tzinfo)
        except ValueError:
            continue
        # 与手动录入共用领域层时间范围校验：超出 2000 ~ 当前年+1 的行拒识
        validate_transaction_time(moment)
        return as_utc(moment)
    raise ValueError(f"无法识别的时间：{raw!r}")


_TRANSFER_KEYWORDS = (
    "零钱充值",
    "零钱提现",
    "零钱通",
    "账户存取",
    "转账",
    "提现",
    "充值",
)
_PREPAID_KEYWORDS = ("购物金", "预付金")
_REFUND_HINTS = ("退款", "退回", "返还")
_REAL_PAYMENT_KEYWORDS = ("商户消费", "消费", "即时到账交易", "付款", "支付")
_REAL_PAYMENT_STATUS = ("支付成功", "交易成功", "已支付", "已付款", "扣款成功")


def _has_refund_hint(context: str, status_text: str) -> bool:
    return any(keyword in context for keyword in _REFUND_HINTS) or any(
        keyword in status_text for keyword in _REFUND_HINTS
    )


def _looks_like_transfer_refund(context: str, status_text: str) -> bool:
    """转账/红包类退款与信用还款属于本人资金回流，不计收入。"""
    if any(keyword in context for keyword in ("信用还款", "信用卡还款", "花呗还款", "借呗还款")):
        return True
    if "还款" in context and any(keyword in context for keyword in ("信用", "信用卡", "花呗", "借呗")):
        return True
    if any(keyword in context for keyword in ("转账", "红包")):
        if _has_refund_hint(context, status_text):
            return True
    return False


def _parse_direction(
    raw: str,
    amount_cents: int,
    trade_type: str,
    description: str,
    status: str = "",
    *,
    merchant: str = "",
    has_refund: bool = False,
) -> Direction:
    """方向判定：收/支 + 交易状态 + 交易分类综合判定。

    优先级：预付金退款/预付金充值 > 转账红包退款/信用还款例外 > 真实退款 >
    交易关闭 > 收/支显式值 > 交易类型关键词兜底 > 真实扣款证据 > 中性兜底。
    """
    text = normalize_header(raw)
    status_text = normalize_header(status)
    trade_text = normalize_header(trade_type)
    context = normalize_header(f"{trade_type} {description}")
    prepaid_context = normalize_header(f"{trade_type} {description} {merchant}")
    is_prepaid = any(keyword in prepaid_context for keyword in _PREPAID_KEYWORDS)

    # 1. 预付金（购物金）：充值计支出、退回计收入，与转账红包/信用还款区分
    if is_prepaid and _has_refund_hint(context, status_text):
        return Direction.INCOME

    # 2. 转账红包类退款、信用还款：即使平台标为收入或不计收支，也按 TRANSFER
    if not is_prepaid and _looks_like_transfer_refund(context, status_text):
        return Direction.TRANSFER

    # 3. 真实退款：支付宝「交易分类=退款」/ 微信「xxx-退款」/ 退款成功，统一计为 INCOME
    if "退款" in trade_text or "退款成功" in status_text:
        return Direction.INCOME

    # 4. 支付宝交易关闭：从未扣款按中性（TRANSFER）；有真实退款对应时保留原支出
    if "交易关闭" in status_text:
        if "收入" in text or text in ("收",):
            return Direction.INCOME
        if has_refund:
            return Direction.EXPENSE
        return Direction.TRANSFER

    # 5. 预付金（购物金）充值：真实付款计支出（即使平台标为「/」或归入转账红包）
    if is_prepaid:
        return Direction.EXPENSE

    # 6. 收/支显式值
    if "不计收支" in text:
        return Direction.TRANSFER
    if "收入" in text or text in ("收", "收入"):
        return Direction.INCOME
    if "支出" in text or text in ("支", "支出"):
        return Direction.EXPENSE

    # 7. 收/支缺失或为「/」：先按交易类型识别内部资金流动（含零钱通等）
    if any(keyword in context for keyword in _TRANSFER_KEYWORDS):
        return Direction.TRANSFER
    if "退款" in context:
        return Direction.INCOME
    # 8. 只有存在真实扣款证据时才计支出，无法判定时按中性处理，避免误计花费
    if any(keyword in context for keyword in _REAL_PAYMENT_KEYWORDS) or any(
        keyword in status_text for keyword in _REAL_PAYMENT_STATUS
    ):
        return Direction.EXPENSE
    return Direction.TRANSFER


def _merchant_matches(left: str, right: str) -> bool:
    left_name = normalize_text(left)
    right_name = normalize_text(right)
    if not left_name or not right_name:
        return False
    return left_name in right_name or right_name in left_name


def _has_refund_match(record: dict, provisional: Sequence[tuple[dict, Direction]]) -> bool:
    """判断关闭单是否存在真实退款流水。

    优先按退款单号由原订单号派生的确定性关系匹配（不受金额、商户与时间窗口限制）；
    未命中时再按金额 + 商户 + 不早于原单的时间兜底，时间窗口不再作为硬性门槛。
    """
    amount = record["amount_cents"]
    merchant = record["merchant"]
    occurred_at = record["occurred_at"]
    for other, direction in provisional:
        if direction is not Direction.INCOME:
            continue
        if other is record:
            continue
        if is_derived_refund_order_id(other["external_id"], record["external_id"]):
            return True
        if other["amount_cents"] != amount:
            continue
        if not _merchant_matches(merchant, other["merchant"]):
            continue
        if other["occurred_at"] - occurred_at >= timedelta(0):
            return True
    return False


def _resolve_source(
    text: str, default_source: Source, explicit_source: Source | None
) -> tuple[Source, tuple[str, ...]]:
    detected = detect_source(text, default=default_source)
    source = explicit_source or detected
    warnings: tuple[str, ...] = ()
    if explicit_source is not None and explicit_source is not detected:
        warnings = (
            f"文件内容探测为 {detected.value}，与指定来源 {explicit_source.value} 不一致，"
            "已按指定来源导入",
        )
    return source, warnings


def _parse_rows(
    rows: Sequence[Sequence[str]],
    *,
    tzinfo: ZoneInfo,
    source: Source,
    encoding: str,
    warnings: tuple[str, ...],
) -> ParseResult:
    """CSV / XLSX 共用的表头识别与逐行校验。"""
    header_index: int | None = None
    columns: dict[str, int] | None = None
    for index, row in enumerate(rows):
        if _is_noise_line(row):
            continue
        columns = _match_header(row)
        if columns is not None:
            header_index = index
            break

    if columns is None or header_index is None:
        return ParseResult(
            source=source,
            encoding=encoding,
            rows=(),
            issues=(
                ParseIssue(
                    line_no=1,
                    status=ImportRowStatus.MISSING_HEADER,
                    detail="未找到账单表头（需要同时包含交易时间与金额列）",
                    raw=redact_text(" | ".join(",".join(row) for row in rows[:3])),
                ),
            ),
            skipped_lines=0,
            header_fields=(),
            rejected_total=1,
            warnings=warnings,
        )

    missing = [field for field in ("occurred_at", "amount", "external_id") if field not in columns]
    if missing:
        return ParseResult(
            source=source,
            encoding=encoding,
            rows=(),
            issues=(
                ParseIssue(
                    line_no=header_index + 1,
                    status=ImportRowStatus.MISSING_COLUMNS,
                    detail=f"表头缺少必要列：{', '.join(missing)}",
                    raw=redact_text(",".join(rows[header_index])),
                ),
            ),
            skipped_lines=0,
            header_fields=tuple(rows[header_index]),
            rejected_total=1,
            warnings=warnings,
        )

    parsed: list[ParsedRow] = []
    pending: list[dict] = []
    issues: list[ParseIssue] = []
    data_rows = 0
    rejected = 0

    for offset, row in enumerate(rows[header_index + 1 :], start=header_index + 2):
        if _is_noise_line(row):
            continue
        data_rows += 1
        joined = ",".join(row)
        if "\ufffd" in joined:
            _add_issue(issues, offset, ImportRowStatus.GARBLED_ROW, "编码异常，无法识别", joined)
            rejected += 1
            continue

        amount_raw = _cell(row, columns.get("amount"))
        time_raw = _cell(row, columns.get("occurred_at"))
        # 外部单号统一去除首尾空白（含尾随制表符）与首部引号，保证配对与去重可匹配
        external_id = _cell(row, columns.get("external_id")).strip().lstrip("\t'\"").strip()
        if not amount_raw or not time_raw:
            _add_issue(issues, offset, ImportRowStatus.MISSING_COLUMNS, "金额或时间缺失", joined)
            rejected += 1
            continue
        if not external_id:
            _add_issue(issues, offset, ImportRowStatus.MISSING_EXTERNAL_ID, "缺少交易单号", joined)
            rejected += 1
            continue

        try:
            signed_cents = parse_amount_to_cents(amount_raw)
        except InvalidAmountError as exc:
            _add_issue(issues, offset, ImportRowStatus.INVALID_AMOUNT, str(exc), joined)
            rejected += 1
            continue

        try:
            occurred_at = _parse_time(time_raw, tzinfo)
        except ValueError as exc:
            _add_issue(issues, offset, ImportRowStatus.INVALID_TIME, str(exc), joined)
            rejected += 1
            continue

        pending.append(
            {
                "occurred_at": occurred_at,
                "signed_cents": signed_cents,
                "amount_cents": abs(signed_cents),
                "merchant": sanitize_cell_text(_cell(row, columns.get("merchant"))),
                "external_id": external_id,
                "description": _cell(row, columns.get("description")),
                "raw_direction": _cell(row, columns.get("direction")),
                "trade_type": _cell(row, columns.get("trade_type")),
                "status": _cell(row, columns.get("status")),
            }
        )

    provisional = [
        (
            item,
            _parse_direction(
                item["raw_direction"],
                item["signed_cents"],
                item["trade_type"],
                item["description"],
                item["status"],
                merchant=item["merchant"],
            ),
        )
        for item in pending
    ]

    for item, direction in provisional:
        if "交易关闭" in normalize_header(item["status"]):
            direction = _parse_direction(
                item["raw_direction"],
                item["signed_cents"],
                item["trade_type"],
                item["description"],
                item["status"],
                merchant=item["merchant"],
                has_refund=_has_refund_match(item, provisional),
            )
        parsed.append(
            ParsedRow(
                occurred_at=item["occurred_at"],
                amount_cents=item["amount_cents"],
                direction=direction,
                merchant=item["merchant"],
                external_id=item["external_id"],
                note=sanitize_cell_text(item["description"]),
                status=item["status"],
            )
        )

    return ParseResult(
        source=source,
        encoding=encoding,
        rows=tuple(parsed),
        issues=tuple(issues),
        # D-09：skippedHeaderRows 只统计表头之前的说明行（支付宝 23、微信 17），
        # 表头之后的空行/页脚另由 issues 或 total_rows 反映，避免口径混淆。
        skipped_lines=header_index,
        header_fields=tuple(rows[header_index]),
        total_rows=data_rows,
        rejected_total=rejected,
        warnings=warnings,
    )


def parse_csv(
    content: bytes,
    *,
    tzinfo: ZoneInfo,
    default_source: Source = Source.ALIPAY,
    explicit_source: Source | None = None,
) -> ParseResult:
    text, encoding = decode_csv(content)
    source, warnings = _resolve_source(text, default_source, explicit_source)
    rows = list(csv.reader(io.StringIO(text)))
    return _parse_rows(rows, tzinfo=tzinfo, source=source, encoding=encoding, warnings=warnings)


# XLSX 本质是 zip 容器；旧版 .xls 是 OLE 复合文档，openpyxl 无法读取，单独提示。
_XLSX_MAGIC = b"PK\x03\x04"
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
# 行数上限：防止压缩率极高的 xlsx（zip 炸弹）被完整展开后占满内存
MAX_XLSX_ROWS = 20000


def detect_format(content: bytes) -> str:
    """按文件头识别账单格式，返回 "xlsx" / "xls" / "csv"。"""
    if content.startswith(_XLSX_MAGIC):
        return "xlsx"
    if content.startswith(_OLE_MAGIC):
        return "xls"
    return "csv"


def _xlsx_cell_text(value: object) -> str:
    """把 openpyxl 单元格值统一转成文本，供表头匹配与行校验复用。"""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, date):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def parse_xlsx(
    content: bytes,
    *,
    tzinfo: ZoneInfo,
    default_source: Source = Source.ALIPAY,
    explicit_source: Source | None = None,
) -> ParseResult:
    encoding = "xlsx"
    workbook = None
    try:
        from openpyxl import load_workbook

        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        sheet = workbook.active
        if sheet is None:
            raise ValueError("工作簿没有可用工作表")
        rows: list[tuple[str, ...]] = []
        truncated = False
        for index, row in enumerate(sheet.iter_rows(values_only=True)):
            if index >= MAX_XLSX_ROWS:
                truncated = True
                break
            rows.append(tuple(_xlsx_cell_text(cell) for cell in row))
    except Exception:  # 坏 xlsx（损坏/伪造 zip）与坏 CSV 同样只拒识不崩溃
        return ParseResult(
            source=explicit_source or default_source,
            encoding=encoding,
            rows=(),
            issues=(
                ParseIssue(
                    line_no=1,
                    status=ImportRowStatus.MISSING_HEADER,
                    detail="无法解析 XLSX 文件（文件损坏或不是有效工作簿）",
                    raw="",
                ),
            ),
            skipped_lines=0,
            header_fields=(),
            rejected_total=1,
        )
    finally:
        if workbook is not None:
            workbook.close()

    head = "\n".join(",".join(row) for row in rows[:40])
    source, warnings = _resolve_source(head, default_source, explicit_source)
    if truncated:
        warnings += (f"XLSX 行数超过上限，仅解析前 {MAX_XLSX_ROWS} 行",)
    return _parse_rows(
        rows, tzinfo=tzinfo, source=source, encoding=encoding, warnings=warnings
    )


def parse_bill(
    content: bytes,
    *,
    tzinfo: ZoneInfo,
    default_source: Source = Source.ALIPAY,
    explicit_source: Source | None = None,
) -> ParseResult:
    """按文件内容自动分发：xlsx 走 openpyxl，csv 走文本解码，无需看扩展名。"""
    fmt = detect_format(content)
    if fmt == "xlsx":
        return parse_xlsx(
            content,
            tzinfo=tzinfo,
            default_source=default_source,
            explicit_source=explicit_source,
        )
    if fmt == "xls":
        return ParseResult(
            source=explicit_source or default_source,
            encoding="xls",
            rows=(),
            issues=(
                ParseIssue(
                    line_no=1,
                    status=ImportRowStatus.MISSING_HEADER,
                    detail="不支持旧版 .xls 账单，请另存为 .xlsx 或 .csv 后重试",
                    raw="",
                ),
            ),
            skipped_lines=0,
            header_fields=(),
            rejected_total=1,
        )
    return parse_csv(
        content,
        tzinfo=tzinfo,
        default_source=default_source,
        explicit_source=explicit_source,
    )
