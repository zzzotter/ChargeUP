from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from app.domain.enums import Direction, ImportRowStatus, Source
from app.domain.services.csv_parser import decode_csv, parse_bill, parse_csv
from tests.support import (
    ALIPAY_CSV,
    BROKEN_CSV,
    WECHAT_CSV,
    make_xlsx,
    wechat_xlsx_bytes,
)

TZ = ZoneInfo("Asia/Shanghai")


def test_alipay_sample_parses():
    result = parse_csv(ALIPAY_CSV.read_bytes(), tzinfo=TZ)

    assert result.source is Source.ALIPAY
    assert result.issues == ()
    assert len(result.rows) == 5

    first = result.rows[0]
    assert first.amount_cents == 3250
    assert first.merchant == "星巴克"
    assert first.external_id == "2026110122001412345678901234"
    # 09:15 Asia/Shanghai -> 01:15 UTC
    assert first.occurred_at == datetime(2026, 11, 2, 1, 15, tzinfo=UTC)

    assert [row.direction for row in result.rows] == [
        Direction.EXPENSE,
        Direction.EXPENSE,
        Direction.EXPENSE,
        Direction.TRANSFER,
        Direction.INCOME,
    ]


def test_wechat_sample_parses_and_skips_transfer():
    result = parse_csv(WECHAT_CSV.read_bytes(), tzinfo=TZ)

    assert result.source is Source.WECHAT
    assert result.issues == ()
    assert len(result.rows) == 4
    assert result.rows[0].amount_cents == 3250
    assert result.rows[2].direction is Direction.TRANSFER


def test_gbk_encoded_file_is_decoded():
    content = WECHAT_CSV.read_text(encoding="utf-8").encode("gb18030")
    decoded, encoding = decode_csv(content)
    assert encoding == "gb18030"
    assert "星巴克" in decoded

    result = parse_csv(content, tzinfo=TZ)
    assert len(result.rows) == 4


def test_broken_rows_are_rejected_without_crashing():
    result = parse_csv(BROKEN_CSV.read_bytes(), tzinfo=TZ)

    assert len(result.rows) == 1
    # skippedHeaderRows 只统计表头前的说明行；本例表头即第 1 行
    assert result.skipped_lines == 0
    assert result.total_rows == 5
    statuses = [issue.status for issue in result.issues]
    assert statuses.count(ImportRowStatus.MISSING_EXTERNAL_ID) == 2
    assert ImportRowStatus.INVALID_AMOUNT in statuses
    assert ImportRowStatus.INVALID_TIME in statuses
    # 拒识原文必须脱敏
    assert all("42000000000000000002" not in issue.raw for issue in result.issues)


def test_missing_header():
    result = parse_csv("随便写点什么\n1,2\n".encode(), tzinfo=TZ)
    assert result.rows == ()
    assert result.issues[0].status is ImportRowStatus.MISSING_HEADER


def test_missing_external_id_column():
    content = "交易时间,金额(元)\n2026-11-02 09:15:00,32.50\n".encode()
    result = parse_csv(content, tzinfo=TZ)
    assert result.rows == ()
    assert result.issues[0].status is ImportRowStatus.MISSING_COLUMNS


def test_garbage_bytes_do_not_crash():
    content = b"\xff\xfe\xff" + "交易时间,金额(元),交易单号\n".encode("gb18030")
    result = parse_csv(content, tzinfo=TZ)
    assert result.rows == ()
    assert result.issues  # 至少有表头识别失败的提示


def test_empty_file():
    result = parse_csv(b"", tzinfo=TZ)
    assert result.rows == ()
    assert result.issues[0].status is ImportRowStatus.MISSING_HEADER


def test_wechat_xlsx_parses_numeric_and_datetime_cells():
    result = parse_bill(wechat_xlsx_bytes(), tzinfo=TZ)

    assert result.source is Source.WECHAT
    assert result.encoding == "xlsx"
    assert result.issues == ()
    assert len(result.rows) == 4

    first = result.rows[0]
    assert first.amount_cents == 3250
    assert first.merchant == "星巴克"
    assert first.external_id == "4200001234202611020000000001"
    # 09:15 Asia/Shanghai -> 01:15 UTC
    assert first.occurred_at == datetime(2026, 11, 2, 1, 15, tzinfo=UTC)

    assert result.rows[2].direction is Direction.TRANSFER
    assert result.rows[3].amount_cents == 2860


def test_alipay_xlsx_with_text_cells_parses():
    content = make_xlsx(
        [
            ["支付宝交易记录明细查询"],
            ["导出时间:[2026-12-01 09:00:00]"],
            ["交易号", "交易创建时间", "交易对方", "商品名称", "金额（元）", "收/支", "类型"],
            [
                "2026110122001412345678901234",
                "2026-11-02 09:15:00",
                "星巴克",
                "拿铁",
                "¥32.50",
                "支出",
                "即时到账交易",
            ],
        ]
    )
    result = parse_bill(content, tzinfo=TZ)

    assert result.source is Source.ALIPAY
    assert result.encoding == "xlsx"
    assert len(result.rows) == 1
    assert result.rows[0].amount_cents == 3250


def test_corrupt_xlsx_is_reported_without_crashing():
    result = parse_bill(b"PK\x03\x04broken", tzinfo=TZ)

    assert result.rows == ()
    assert result.issues[0].status is ImportRowStatus.MISSING_HEADER
    assert "XLSX" in result.issues[0].detail


def test_legacy_xls_is_rejected_with_hint():
    result = parse_bill(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1rest", tzinfo=TZ)

    assert result.rows == ()
    assert result.issues[0].status is ImportRowStatus.MISSING_HEADER
    assert ".xls" in result.issues[0].detail


# ---------------------------------------------------------------- D-01 / D-02


def test_explicit_direction_wins_over_transfer_keywords():
    """D-02：收/支显式值优先；只有收/支为「/」时才用交易类型兜底。"""
    content = (
        "交易时间,交易类型,交易对方,商品,收/支,金额(元),交易单号\n"
        "2026-11-01 10:00:00,转账,张三,转账,收入,1500.00,T1\n"
        "2026-11-02 10:00:00,其他,闲鱼,闲鱼转账,支出,15.00,T2\n"
    ).encode()
    result = parse_csv(content, tzinfo=TZ)
    assert [row.direction for row in result.rows] == [Direction.INCOME, Direction.EXPENSE]


def test_zero_money_recharge_is_transfer():
    """D-01：微信「零钱充值」收/支为「/」，应按内部资金流动判 TRANSFER。"""
    content = (
        "交易时间,交易类型,交易对方,商品,收/支,金额(元),交易单号\n"
        "2026-11-03 10:00:00,零钱充值,/,/,/,500.00,T3\n"
    ).encode()
    result = parse_csv(content, tzinfo=TZ)
    assert result.rows[0].direction is Direction.TRANSFER


# --------------------------------------------------------------------- D-04


def test_single_bad_byte_only_rejects_its_row():
    """D-04：GBK 账单出现单个非法字节时，其余正常流水仍应入库。"""
    text = (
        "交易时间,交易类型,交易对方,商品,收/支,金额(元),交易单号\n"
        "2026-11-02 09:15:00,商户消费,星巴克,拿铁,支出,32.50,T1\n"
        "2026-11-03 09:15:00,商户消费,京东,数据线,支出,49.00,T2\n"
    )
    content = text.encode("gb18030").replace(b"T1", b"T1\x80", 1)
    result = parse_csv(content, tzinfo=TZ)

    assert len(result.rows) == 1
    assert result.rejected_total == 1
    assert result.issues[0].status is ImportRowStatus.GARBLED_ROW


# --------------------------------------------------------------------- D-06


def test_formula_injection_prefix_is_escaped():
    """D-06：= + - @ 开头的商户/备注前置单引号，避免被表格软件当公式执行。"""
    content = (
        "交易时间,交易类型,交易对方,商品,收/支,金额(元),交易单号\n"
        "2026-11-02 09:15:00,商户消费,=cmd|' /c calc'!A1,@SUM(A1),支出,32.50,T1\n"
    ).encode()
    result = parse_csv(content, tzinfo=TZ)
    assert result.rows[0].merchant.startswith("'=")
    assert result.rows[0].note.startswith("'@")


# --------------------------------------------------------------------- D-09


def test_skipped_header_rows_counts_leading_explanations():
    """D-09：表头前的说明行计入 skippedHeaderRows（支付宝样本为 23 行）。"""
    result = parse_csv(ALIPAY_CSV.read_bytes(), tzinfo=TZ)
    assert result.skipped_lines == 23
