"""[TC-E2E-01..07] 第 20 天 P0 冒烟：验收清单对应的最小可用性门禁。

P0 任何一项失败都阻断 P1/P2 回归（AC-F-09）。完整 P0 验收见根目录《P0 集成验收测试报告》。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from itlib.http import ApiClient

pytestmark = pytest.mark.e2e

CHECKLIST = json.loads((Path(__file__).resolve().parents[2] / "data" / "e2e_checklist.json").read_text(encoding="utf-8"))[
    "p0_smoke"
]


@pytest.mark.e2e
@pytest.mark.parametrize("row", CHECKLIST, ids=[row["id"] for row in CHECKLIST])
def test_p0_smoke(api: ApiClient, row):
    """[TC-E2E-01] AC-F-09 P0 冒烟：清单中的端点必须返回预期状态。"""
    path = row["path"]
    method = row["method"]
    expect = row["expect_status"]

    if path == "/openapi.json":
        response = api.root_get(path)
    elif path.startswith("/health"):
        response = api.get(path)
    else:
        response = api.request(method, path, params=row.get("params"))

    assert response.status in expect, (
        f"{method} {path} 期望 {expect}，实际 {response.status}：{response.text[:300]}"
    )


@pytest.mark.e2e
def test_p0_list_contract(api: ApiClient):
    """[TC-E2E-02] AC-B-07 P0 列表：分页结构与金额整数分。"""
    from itlib.validators import assert_page

    response = api.get("/transactions", params={"page": 1, "pageSize": 5})
    assert response.status == 200
    assert_page(response.json(), item_dto="Transaction")


@pytest.mark.e2e
def test_p0_soft_delete_guard(api: ApiClient):
    """[TC-E2E-03] AC-E-01 P0 底线：硬删除仍被拦截（不得为 204）。"""
    response = api.delete("/transactions/999999", params={"hard": "true"})
    assert response.status != 204, "不存在的交易也不得返回 204 硬删成功"
    assert response.status in (404, 405), f"期望 404/405，实际 {response.status}"