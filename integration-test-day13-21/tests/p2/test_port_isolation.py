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
    """[TC-P2-50] AC-D-04 端口隔离：以 Transaction id 调劝阻接口必须 404。

    两张表自增 id 可能重叠；若冲突则再建交易重试（最多 5 次），避免用 skip 掩盖端口问题。
    """
    transaction_id = None
    # 先确认劝阻路由本身存在（否则 404 无法区分“路由缺失”与“资源不属于该端口”）
    probe_intent = create_intent(api, cleanup, item_name=unique("IT-隔离探针"), price=100)
    probe = api.post(ENDPOINTS["intent_persuasion"].format(id=probe_intent["id"]), json={"persona": "DIRECT"})
    if probe.missing:
        pytest.skip("劝阻端点未实现（第 18 天交付）")

    for attempt in range(200):
        candidate = _create_transaction(api, cleanup, unique(f"IT-隔离交易{attempt}"))
        collision = api.get(ENDPOINTS["intent_detail"].format(id=candidate))
        if collision.status != 200:
            transaction_id = candidate
            break
    if transaction_id is None:
        pytest.skip("连续 200 个交易 id 均与购买意图冲突，无法构造隔离样本")

    response = api.post(ENDPOINTS["intent_persuasion"].format(id=transaction_id), json={"persona": "DIRECT"})
    assert response.status == 404, (
        f"劝阻接口不得接受 Transaction（应 404），实际 {response.status}：{response.text[:200]}"
    )


@pytest.mark.p2
def test_persuasion_rejects_object_smuggling(api: ApiClient, cleanup, unique):
    """[TC-P2-51] AC-D-04 端口隔离：夹带交易对象不得影响劝阻语义。

    契约未规定 `extra=forbid`：允许 422 拒识，或 200 忽略；后者必须满足
    “响应只含 Persuasion 字段、不回显交易数据、不改变意图状态”。
    """
    intent = create_intent(api, cleanup, item_name=unique("IT-走私"), price=1000)
    response = api.post(
        ENDPOINTS["intent_persuasion"].format(id=intent["id"]),
        json={"persona": "DIRECT", "transactionId": "1", "transaction": {"id": "1", "amount": 999}},
    )
    if response.missing:
        pytest.skip("劝阻端点未实现（第 18 天交付）")

    if response.status == 422:
        return  # 明确拒识，符合隔离预期

    assert response.status == 200, f"应 200（忽略）或 422（拒识），实际 {response.status}：{response.text[:200]}"
    body = response.json()
    assert "transaction" not in body and "transactionId" not in body, f"响应回显了交易字段：{body!r}"
    assert "amount" not in body, f"劝阻响应不应包含交易金额：{body!r}"
    detail = api.get(ENDPOINTS["intent_detail"].format(id=intent["id"]))
    assert detail.status == 200 and detail.json()["status"] == "CREATED", "走私字段不应改变意图状态"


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
    response = api.root_get("/openapi.json")
    if response.missing:
        pytest.skip("OpenAPI 未开启（DOCS_ENABLED=false）")
    assert response.status == 200

    paths = response.json().get("paths", {})
    forbidden = [path for path in paths if ("review" in path) or ("transactions" in path and "persuasion" in path)]
    assert not forbidden, f"OpenAPI 暴露了跨端口路径：{forbidden}"