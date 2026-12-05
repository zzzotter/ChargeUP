"""P1 物品档案 / P2 购买意图接口回归测试（对齐《页面清单》§7.3/§7.4）。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

_BASE = "/api/v1"


def _iso(days_ago: int = 0) -> str:
    return (datetime.now(UTC) - timedelta(days=days_ago)).isoformat()


def _create_item(client, **overrides):
    payload = {
        "name": "降噪耳机",
        "price": 129900,
        "purchasedAt": _iso(30),
        "firstWornAt": _iso(10),
    }
    payload.update(overrides)
    return client.post(f"{_BASE}/wardrobe-items", json=payload)


def _create_intent(client, **overrides):
    payload = {"itemName": "AirPods Pro 黑色", "price": 189900}
    payload.update(overrides)
    return client.post(f"{_BASE}/purchase-intents", json=payload)


# --------------------------------------------------------------------- P1


def test_wardrobe_crud_and_daily_cost(api_client):
    response = _create_item(api_client)
    assert response.status_code == 201
    body = response.json()
    assert body["price"] == 129900
    assert body["daysSince"] in (10, 11)
    assert 0 < body["dailyCost"] <= body["price"]
    assert [event["label"] for event in body["wornTimeline"]] == ["购入", "首次穿着"]

    detail = api_client.get(f"{_BASE}/wardrobe-items/{body['id']}")
    assert detail.status_code == 200
    assert detail.json()["name"] == "降噪耳机"


def test_wardrobe_zero_price_allowed(api_client):
    body = _create_item(api_client, price=0).json()
    assert body["dailyCost"] == 0


def test_wardrobe_soft_delete_hides_item(api_client):
    item_id = _create_item(api_client).json()["id"]
    assert api_client.delete(f"{_BASE}/wardrobe-items/{item_id}").status_code == 204
    assert api_client.get(f"{_BASE}/wardrobe-items/{item_id}").status_code == 404
    assert api_client.get(f"{_BASE}/wardrobe-items").json()["items"] == []


def test_wardrobe_image_hash_reuses_existing_url(api_client):
    _create_item(
        api_client,
        name="白鞋",
        imageHash="a" * 64,
        imageUrl="https://cdn.example.com/shoe.png",
    )
    body = _create_item(api_client, name="同图复用", imageHash="a" * 64).json()
    assert body["imageUrl"] == "https://cdn.example.com/shoe.png"


def test_wardrobe_module_switch_returns_409(api_client):
    api_client.patch(f"{_BASE}/settings", json={"modules": {"wardrobe": False}})
    response = api_client.get(f"{_BASE}/wardrobe-items")
    assert response.status_code == 409
    assert response.json()["code"] == "MODULE_DISABLED"


# --------------------------------------------------------------------- P2


def test_intent_state_machine_and_one_time_defer(api_client):
    intent = _create_intent(api_client).json()
    assert intent["status"] == "CREATED"

    # 未进入冷静期不能直接决策
    blocked = api_client.post(
        f"{_BASE}/purchase-intents/{intent['id']}/decision", json={"decision": "BOUGHT"}
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "INVALID_STATE_TRANSITION"

    cooling = api_client.post(f"{_BASE}/purchase-intents/{intent['id']}/cooling")
    assert cooling.status_code == 200
    assert cooling.json()["status"] == "COOLING_DOWN"
    assert cooling.json()["remainingSeconds"] > 40 * 3600

    deferred = api_client.post(f"{_BASE}/purchase-intents/{intent['id']}/defer")
    assert deferred.status_code == 200
    assert deferred.json()["deferredOnce"] is True

    second = api_client.post(f"{_BASE}/purchase-intents/{intent['id']}/defer")
    assert second.status_code == 409

    decided = api_client.post(
        f"{_BASE}/purchase-intents/{intent['id']}/decision", json={"decision": "BOUGHT"}
    )
    assert decided.status_code == 200
    assert decided.json()["status"] == "DECIDED"
    assert decided.json()["decision"] == "BOUGHT"

    again = api_client.post(
        f"{_BASE}/purchase-intents/{intent['id']}/decision", json={"decision": "ABANDONED"}
    )
    assert again.status_code == 409


def test_intent_similarity_matches_same_model_different_color(api_client):
    _create_item(api_client, name="AirPods Pro 白色", price=199900)
    intent = _create_intent(api_client).json()

    response = api_client.post(f"{_BASE}/purchase-intents/{intent['id']}/similar")
    assert response.status_code == 200
    items = response.json()
    assert items
    assert items[0]["name"] == "AirPods Pro 白色"
    assert 0 < items[0]["similarity"] <= 1


def test_intent_persuasion_degrades_without_api_key(api_client):
    api_client.patch(f"{_BASE}/settings", json={"hourlyRate": 10000})
    intent = _create_intent(api_client).json()

    response = api_client.post(
        f"{_BASE}/purchase-intents/{intent['id']}/persuasion",
        json={"persona": "DIRECT"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["degraded"] is True
    assert body["text"]
    assert body["workHours"] == 19.0


def test_intent_module_switch_returns_409(api_client):
    api_client.patch(f"{_BASE}/settings", json={"modules": {"intents": False}})
    response = api_client.get(f"{_BASE}/purchase-intents")
    assert response.status_code == 409
    assert response.json()["code"] == "MODULE_DISABLED"


def test_intent_price_must_be_strict_integer(api_client):
    assert _create_intent(api_client, price=189900.0).status_code == 422
    assert _create_intent(api_client, price=0).status_code == 422
