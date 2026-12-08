"""[TC-P2-50..53] AI 端口隔离（AC-D-04，P0 底线）。

契约：PersuasionPort 仅接受 PurchaseIntent；ReviewPort 仅接受 Transaction；两端口 API 物理隔离。
REST 层可验证：
1) 用 Transaction 的 id 调劝阻接口 → 404；
2) 劝阻接口不接受 transactionId 之类的对象走私字段 → 422；
3) ReviewPort 不对外暴露端点；
4) OpenAPI 中不存在 /transactions/{id}/persuasion、/review 之类路径。
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from itlib.contract import ENDPOINTS, NON_CONTRACT_PATHS
from itlib.factories import create_intent
from itlib.http import ApiClient

pytestmark = pytest.mark.p2


def _create_transaction(api: ApiClient, cleanup, unique: str) -> str:
    payload = {
        "merchant": unique,
        "amount": 1000,
        "direction": "EXPENSE",
        "occurredAt": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
    }
    response = api.post("/transactions", json=payload)
    assert response.status == 201, f"创建交易失败：{response.status} {response.text[:300]}"
    transaction_id = str(response.json()["id"])
    cleanup.append(lambda: api.delete(f"/transactions/{transaction_id}"))
    return transaction_id


@pytest.mark.p2
def test_persuasion_rejects_transaction_id(api: ApiClient, cleanup, unique):
    """[TC-P2-50] AC-D-04 端口隔离：以 Transaction id 调劝阻接口必须 404。"""
    transaction_id = _create_transaction(api, cleanup, unique("IT-隔离交易"))

    # 若该 id 恰好也是一条购买意图（两个表自增 id 可能重叠），本用例无法区分，跳过
    collision = api.get(ENDPOINTS["intent_detail"].format(id=transaction_id))
    if collision.status == 200:
        pytest.skip(f"id 冲突：Transaction#{transaction_id} 恰好也是 PurchaseIntent，无法区分端口")

    response = api.post(ENDPOINTS["intent_persuasion"].format(id=transaction_id), json={"persona": "DIRECT"})
    if response.missing:
        pytest.skip("劝阻端点未实现（第 18 天交付）")
    assert response.status == 404, (
        f"劝阻接口不得接受 Transaction（应 404），实际 {response.status}：{response.text[:200]}"
    )


@pytest.mark.p2
def test_persuasion_rejects_object_smuggling(api: ApiClient, cleanup, unique):
    """[TC-P2-51] AC-D-04 端口隔离：劝阻请求体夹带 transactionId 必须 422。"""
    intent = create_intent(api, cleanup, item_name=unique("IT-走私"), price=1000)
    response = api.post(
        ENDPOINTS["intent_persuasion"].format(id=intent["id"]),
        json={"persona": "DIRECT", "transactionId": "1", "transaction": {"id": "1"}},
    )
    if response.missing:
        pytest.skip("劝阻端点未实现（第 18 天交付）")
    assert response.status == 422, (
        f"夹带 Transaction 字段应 422（契约只允许 persona），实际 {response.status}：{response.text[:200]}"
    )


@pytest.mark.p2
def test_review_port_has_no_public_endpoint(api: ApiClient):
    """[TC-P2-52] AC-D-04 端口隔离：ReviewPort 不对外暴露（非契约路径必须 404）。"""
    review_paths = [path for path in NON_CONTRACT_PATHS if "review" in path]
    assert review_paths, "用例配置错误：NON_CONTRACT_PATHS 中缺少 review 路径"

    for path in review_paths:
        for method in ("GET", "POST"):
            response = api.request(method, path.replace("{id}", "1"))
            assert response.status in (404, 405), (
                f"ReviewPort 不应暴露 {method} {path}，实际 {response.status}"
            )


@pytest.mark.p2
def test_openapi_has_no_cross_port_paths(api: ApiClient):
    """[TC-P2-53] AC-D-04 端口隔离：OpenAPI 中不得出现交易侧劝阻/复盘路径。"""
    response = api.get("/openapi.json")
    if response.missing:
        pytest.skip("OpenAPI 未开启（DOCS_ENABLED=false）")
    assert response.status == 200

    paths = response.json().get("paths", {})
    forbidden = [path for path in paths if ("review" in path) or ("transactions" in path and "persuasion" in path)]
    assert not forbidden, f"OpenAPI 暴露了跨端口路径：{forbidden}"