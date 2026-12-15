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


def test_out_of_range_years_are_rejected_as_invalid_time():
    content = (
        "交易时间,金额(元),交易单号\n"
        "1900-01-01 10:00:00,12.00,OLD-001\n"
        "2099-01-01 10:00:00,13.00,FUTURE-001\n"
        "2026-11-02 09:15:00,32.50,OK-001\n"
    ).encode()
    result = parse_csv(content, tzinfo=TZ)

    assert [row.external_id for row in result.rows] == ["OK-001"]
    assert result.rejected_total == 2
    assert [issue.status for issue in result.issues] == [
        ImportRowStatus.INVALID_TIME,
        ImportRowStatus.INVALID_TIME,
    ]
    assert all("合理范围" in issue.detail for issue in result.issues)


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


# ------------------------------------------------------- BE-01 状态与关闭单


def test_alipay_closed_orders_and_refund_status():
    content = (
        "交易时间,交易类型,交易对方,商品,收/支,金额(元),交易状态,交易单号\n"
        "2026-11-02 09:15:00,即时到账交易,淘宝,卫衣,支出,199.00,交易成功,A1\n"
        "2026-11-03 09:15:00,即时到账交易,淘宝,半退款,支出,50.00,交易关闭,A2\n"
        "2026-11-04 09:15:00,即时到账交易,淘宝,全额退,支出,80.00,交易关闭,A3\n"
        "2026-11-05 09:15:00,即时到账交易,淘宝,全额退款,收入,80.00,退款成功,A4\n"
        "2026-11-06 09:15:00,转账红包,张三,红包退回,不计收支,20.00,退款成功,A5\n"
        "2026-11-07 09:15:00,信用还款,信用卡,还款,不计收支,500.00,交易成功,A6\n"
    ).encode()
    result = parse_csv(content, tzinfo=TZ)
    assert result.issues == ()
    # 未扣款的关闭单不计支出；有真实退款的关闭单保留原支出；退款计收入；红包退回/信用还款按转账
    assert [row.direction for row in result.rows] == [
        Direction.EXPENSE,
        Direction.TRANSFER,
        Direction.EXPENSE,
        Direction.INCOME,
        Direction.TRANSFER,
        Direction.TRANSFER,
    ]
    assert result.rows[1].status == "交易关闭"
    assert result.rows[3].status == "退款成功"


def test_alipay_trade_category_refund_is_income():
    content = (
        "交易时间,交易分类,交易对方,商品,收/支,金额(元),交易状态,交易单号\n"
        "2026-11-02 09:15:00,退款,星巴克,拿铁退款,不计收支,32.50,退款成功,R1\n"
        "2026-11-03 09:15:00,即时到账交易,淘宝,未扣款,不计收支,18.00,交易关闭,R2\n"
    ).encode()
    result = parse_csv(content, tzinfo=TZ)
    assert [row.direction for row in result.rows] == [Direction.INCOME, Direction.TRANSFER]


def test_wechat_refund_status_keeps_original_expense_and_marks_refund_income():
    content = (
        "交易时间,交易类型,交易对方,商品,收/支,金额(元),当前状态,交易单号\n"
        "2026-11-02 09:15:00,商户消费,星巴克,拿铁,支出,32.50,已全额退款,W1\n"
        "2026-11-03 09:15:00,商户消费-退款,星巴克,拿铁退款,收入,32.50,已全额退款,W2\n"
    ).encode()
    result = parse_csv(content, tzinfo=TZ)
    assert [row.direction for row in result.rows] == [Direction.EXPENSE, Direction.INCOME]
    assert [row.status for row in result.rows] == ["已全额退款", "已全额退款"]


def test_external_id_strips_trailing_whitespace_and_tab():
    content = (
        "交易时间,金额(元),交易单号\n"
        '2026-11-02 09:15:00,32.50,"T-TAB\t "\n'
    ).encode()
    result = parse_csv(content, tzinfo=TZ)
    assert result.rows[0].external_id == "T-TAB"


# ------------------------------------------- 第二轮集成：零钱通 / 超窗口退款 / 预付金


def test_zero_money_fund_transfers_are_transfer():
    content = (
        "交易时间,交易类型,交易对方,商品,收/支,金额(元),当前状态,交易单号\n"
        "2026-11-02 09:15:00,零钱通转入,理财通,零钱通转入,/,100.00,支付成功,Z1\n"
        "2026-11-03 09:15:00,转入零钱通,理财通,转入零钱通,/,200.00,支付成功,Z2\n"
        "2026-11-04 09:15:00,零钱通转出,理财通,零钱通转出,/,50.00,支付成功,Z3\n"
        "2026-11-05 09:15:00,零钱通提现,理财通,提现,/,30.00,支付成功,Z4\n"
    ).encode()
    result = parse_csv(content, tzinfo=TZ)
    assert [row.direction for row in result.rows] == [Direction.TRANSFER] * 4


def test_missing_direction_uses_trade_type_before_defaulting():
    content = (
        "交易时间,交易类型,交易对方,商品,金额(元),当前状态,交易单号\n"
        "2026-11-02 09:15:00,零钱通转入,理财通,零钱通转入,100.00,支付成功,M1\n"
        "2026-11-03 09:15:00,商户消费,星巴克,拿铁,32.50,支付成功,M2\n"
        "2026-11-04 09:15:00,其他,未知,未知,10.00,,M3\n"
    ).encode()
    result = parse_csv(content, tzinfo=TZ)
    assert [row.direction for row in result.rows] == [
        Direction.TRANSFER,
        Direction.EXPENSE,
        Direction.TRANSFER,
    ]


def test_closed_order_with_long_delayed_derived_refund_keeps_expense():
    content = (
        "交易时间,交易类型,交易对方,商品,收/支,金额(元),交易状态,交易单号\n"
        "2026-11-01 09:15:00,即时到账交易,淘宝,卫衣,支出,100.00,交易关闭,ORD-9001\n"
        "2026-12-20 09:15:00,退款,淘宝,卫衣退款,收入,100.00,退款成功,ORD-9001-1\n"
        "2026-11-02 09:15:00,即时到账交易,京东,耳机,支出,80.00,交易关闭,ORD-9002\n"
        "2026-12-25 09:15:00,退款,淘宝,耳机退款,收入,40.00,退款成功,ORD-9002-1\n"
        "2026-11-03 09:15:00,即时到账交易,淘宝,日用品,支出,50.00,交易关闭,ORD-9003\n"
        "2026-12-30 09:15:00,即时到账交易,淘宝,日用品退款,收入,50.00,退款成功,ORD-OTHER\n"
    ).encode()
    result = parse_csv(content, tzinfo=TZ)
    assert [row.direction for row in result.rows] == [
        Direction.EXPENSE,
        Direction.INCOME,
        Direction.EXPENSE,
        Direction.INCOME,
        Direction.EXPENSE,
        Direction.INCOME,
    ]


def test_prepaid_shopping_fund_charge_and_refund_are_expense_and_income():
    content = (
        "交易时间,交易类型,交易对方,商品,收/支,金额(元),当前状态,交易单号\n"
        "2026-11-02 09:15:00,转账红包,购物金,购物金充值,支出,50.00,支付成功,G1\n"
        "2026-11-03 09:15:00,转账红包,购物金,购物金退回,不计收支,20.00,退款成功,G1-1\n"
        "2026-11-04 09:15:00,转账红包,购物金,购物金充值,/,30.00,支付成功,G2\n"
        "2026-11-05 09:15:00,转账红包,张三,红包退回,不计收支,20.00,退款成功,RED1\n"
        "2026-11-06 09:15:00,转账红包,预付金,退回,/,10.00,已退回,ADV1\n"
    ).encode()
    result = parse_csv(content, tzinfo=TZ)
    assert [row.direction for row in result.rows] == [
        Direction.EXPENSE,
        Direction.INCOME,
        Direction.EXPENSE,
        Direction.TRANSFER,
        Direction.INCOME,
    ]
