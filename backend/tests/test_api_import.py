from __future__ import annotations

from tests.support import ALIPAY_CSV, BROKEN_CSV, WECHAT_CSV, wechat_xlsx_bytes

BASE = "/api/v1"


def upload(client, filename: str, content: bytes, **extra):
    return client.post(
        f"{BASE}/imports/csv",
        files={"file": (filename, content, "text/csv")},
        data=extra or None,
    )


def test_import_is_idempotent(api_client):
    content = ALIPAY_CSV.read_bytes()

    first = upload(api_client, "alipay.csv", content)
    assert first.status_code == 201
    body = first.json()
    assert body["recognized"] == 5
    assert body["created"] == 5
    assert body["duplicated"] == 0
    assert body["failed"] == 0
    assert body["importId"].isdigit()
    assert body["durationMs"] >= 0

    second = upload(api_client, "alipay.csv", content)
    assert second.status_code == 200
    assert second.json()["created"] == 0
    assert second.json()["duplicated"] == 5
    assert second.json()["recognized"] == 5

    listed = api_client.get(f"{BASE}/transactions").json()
    assert listed["total"] == 5  # 重复导入不产生重复流水


def test_import_history_and_report(api_client):
    first = upload(api_client, "alipay.csv", ALIPAY_CSV.read_bytes()).json()

    history = api_client.get(f"{BASE}/imports").json()
    assert history["total"] == 1
    assert history["items"][0]["id"] == first["importId"]
    assert history["items"][0]["created"] == 5

    report = api_client.get(f"{BASE}/imports/{first['importId']}/report").json()
    assert report["importId"] == first["importId"]
    assert report["created"] == 5


def test_import_wechat_gbk(api_client):
    content = WECHAT_CSV.read_text(encoding="utf-8").encode("gb18030")
    response = upload(api_client, "wechat.csv", content)
    assert response.status_code == 201
    body = response.json()
    assert body["created"] == 4

    transfers = api_client.get(
        f"{BASE}/transactions", params={"direction": "TRANSFER"}
    ).json()
    assert transfers["total"] == 1


def test_bad_rows_are_reported_not_fatal(api_client):
    response = upload(api_client, "broken.csv", BROKEN_CSV.read_bytes())
    assert response.status_code == 201
    body = response.json()
    assert body["created"] == 1
    assert body["failed"] == 4
    assert len(body["failures"]) == 4
    assert all("42000000000000000002" not in (item.get("raw") or "") for item in body["failures"])


def test_import_rejects_out_of_range_dates(api_client):
    content = (
        "交易时间,金额(元),交易单号\n"
        "1900-01-01 10:00:00,12.00,OLD-001\n"
        "2099-01-01 10:00:00,13.00,FUTURE-001\n"
        "2026-11-02 09:15:00,32.50,OK-001\n"
    ).encode()
    response = upload(api_client, "years.csv", content)
    assert response.status_code == 201
    body = response.json()
    assert body["created"] == 1
    assert body["failed"] == 2
    assert len(body["failures"]) == 2
    listed = api_client.get(f"{BASE}/transactions").json()
    assert listed["total"] == 1
    assert listed["items"][0]["externalId"] == "OK-001"


def test_missing_header_is_reported(api_client):
    response = upload(api_client, "unknown.csv", b"foo,bar\n1,2\n")
    assert response.status_code == 200
    body = response.json()
    assert body["created"] == 0
    assert "表头" in body["failures"][0]["reason"]


def test_import_wechat_xlsx(api_client):
    response = upload(api_client, "wechat.xlsx", wechat_xlsx_bytes())
    assert response.status_code == 201
    body = response.json()
    assert body["created"] == 4
    assert body["failed"] == 0

    listed = api_client.get(f"{BASE}/transactions").json()
    assert listed["total"] == 4


def test_rejects_unsupported_filename(api_client):
    for filename in ("bill.pdf", "bill.xls", "bill.txt"):
        response = upload(api_client, filename, b"whatever")
        assert response.status_code == 422
        assert ".csv" in response.json()["message"]


def test_rejects_manual_source(api_client):
    response = upload(api_client, "alipay.csv", ALIPAY_CSV.read_bytes(), source="MANUAL")
    assert response.status_code == 422


def test_long_and_path_filename_is_sanitized(api_client):
    long_name = "长" * 300 + ".csv"
    response = upload(api_client, long_name, ALIPAY_CSV.read_bytes())
    assert response.status_code == 201, response.text
    stored = api_client.get(f"{BASE}/imports").json()["items"][0]["filename"]
    assert len(stored) <= 255
    assert stored.endswith(".csv")
    assert stored == "长" * 251 + ".csv"

    path_response = upload(api_client, "folder/sub/bill.csv", ALIPAY_CSV.read_bytes())
    assert path_response.status_code == 200, path_response.text
    history = api_client.get(f"{BASE}/imports").json()["items"]
    assert history[0]["filename"] == "bill.csv"


# ---------------------------------------------- BE-01 / BE-07 导入与总额法


def test_import_links_partial_refund_and_uses_gross_statistics(api_client):
    content = (
        "交易时间,交易类型,交易对方,商品,收/支,金额(元),交易状态,交易单号\n"
        "2026-11-02 09:15:00,即时到账交易,淘宝,卫衣,支出,100.00,交易成功,F1\n"
        "2026-11-03 09:15:00,即时到账交易,淘宝,未扣款,支出,80.00,交易关闭,F2\n"
        "2026-11-04 09:15:00,即时到账交易,淘宝,部分退款,收入,40.00,退款成功,F3\n"
    ).encode()
    response = upload(api_client, "refund.csv", content)
    assert response.status_code == 201
    assert response.json()["created"] == 3

    items = api_client.get(f"{BASE}/transactions").json()["items"]
    by_external = {item["externalId"]: item for item in items}
    original = by_external["F1"]
    closed = by_external["F2"]
    refund = by_external["F3"]
    assert closed["direction"] == "TRANSFER"
    assert refund["direction"] == "INCOME"
    assert refund["refundOfTransactionId"] == original["id"]
    assert refund["status"] == "refund"

    summary = api_client.get(f"{BASE}/stats/summary", params={"month": "2026-11"}).json()
    assert summary["totalExpense"] == 10000
    assert summary["totalIncome"] == 4000
    assert summary["excludedRefundCount"] == 1
    assert summary["excludedTransferCount"] == 1
    assert summary["netBalance"] == 6000


def test_import_second_round_rules_end_to_end(api_client):
    """零钱通划转、超窗口派生单号退款、预付金充退回与跨月退款关联。"""
    content = (
        "交易时间,交易类型,交易对方,商品,收/支,金额(元),交易状态,交易单号\n"
        "2026-01-05 09:15:00,即时到账交易,淘宝,卫衣,支出,100.00,交易关闭,ORD-100\n"
        "2026-03-20 09:15:00,退款,淘宝,卫衣退款,收入,100.00,退款成功,ORD-100-1\n"
        "2026-02-10 09:15:00,转账红包,购物金,购物金充值,支出,50.00,交易成功,GIFT-1\n"
        "2026-02-20 09:15:00,转账红包,购物金,购物金退回,不计收支,20.00,退款成功,GIFT-1-1\n"
        "2026-02-15 09:15:00,零钱通转入,理财通,零钱通转入,/,200.00,支付成功,ZT-1\n"
    ).encode()
    response = upload(api_client, "second-round.csv", content)
    assert response.status_code == 201, response.text
    assert response.json()["created"] == 5

    items = api_client.get(f"{BASE}/transactions").json()["items"]
    by_external = {item["externalId"]: item for item in items}
    assert by_external["ORD-100"]["direction"] == "EXPENSE"
    assert by_external["ORD-100-1"]["direction"] == "INCOME"
    assert by_external["GIFT-1"]["direction"] == "EXPENSE"
    assert by_external["GIFT-1-1"]["direction"] == "INCOME"
    assert by_external["ZT-1"]["direction"] == "TRANSFER"

    assert by_external["ORD-100-1"]["refundOfTransactionId"] == by_external["ORD-100"]["id"]
    assert by_external["GIFT-1-1"]["refundOfTransactionId"] == by_external["GIFT-1"]["id"]

    january = api_client.get(f"{BASE}/stats/summary", params={"month": "2026-01"}).json()
    assert january["totalExpense"] == 10000
    assert january["totalIncome"] == 0
    february = api_client.get(f"{BASE}/stats/summary", params={"month": "2026-02"}).json()
    assert february["totalExpense"] == 5000
    assert february["totalIncome"] == 2000
    assert february["refundIncomeCount"] == 1
    assert february["netBalance"] == 3000
    march = api_client.get(f"{BASE}/stats/summary", params={"month": "2026-03"}).json()
    assert march["totalIncome"] == 10000
    assert march["refundIncomeCount"] == 1
