"""P1 物品档案 / P2 购买意图接口回归测试（对齐《页面清单》§7.3/§7.4）。"""

from __future__ import annotations

import hashlib
import io
from datetime import UTC, datetime, timedelta

from PIL import Image

_BASE = "/api/v1"


def _make_image(fmt: str) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (1, 1), (255, 0, 0)).save(buffer, fmt)
    return buffer.getvalue()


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


# ------------------------------------------------- BE-04 衣橱图片真实上传


def test_wardrobe_image_upload_serves_static_file_and_associates_item(
    client_factory, tmp_path
):
    upload_dir = tmp_path / "uploads"
    content = _make_image("JPEG")
    with client_factory(upload_dir=str(upload_dir)) as client:
        uploaded = client.post(
            f"{_BASE}/wardrobe-items/image",
            files={"file": ("look.jpg", content, "image/jpeg")},
        )
        assert uploaded.status_code == 200, uploaded.text
        body = uploaded.json()
        assert body["imageUrl"].startswith("/uploads/wardrobe/")
        assert body["imageUrl"].endswith(".jpg")
        assert len(body["imageHash"]) == 64
        assert body["imageHash"] == hashlib.sha256(content).hexdigest()

        served = client.get(body["imageUrl"])
        assert served.status_code == 200
        assert served.content == content

        item = _create_item(
            client,
            name="外套",
            imageHash=body["imageHash"],
            imageUrl=body["imageUrl"],
        )
        assert item.status_code == 201, item.text
        item_id = item.json()["id"]
        assert item.json()["imageUrl"] == body["imageUrl"]
        detail = client.get(f"{_BASE}/wardrobe-items/{item_id}").json()
        assert detail["imageUrl"] == body["imageUrl"]
        files = list(upload_dir.rglob("*.jpg"))
        assert len(files) == 1
        assert files[0].read_bytes() == content


def test_wardrobe_image_upload_rejects_invalid_type_empty_and_oversize(
    client_factory, tmp_path
):
    with client_factory(
        upload_dir=str(tmp_path / "uploads"), wardrobe_image_max_bytes=16
    ) as client:
        invalid_type = client.post(
            f"{_BASE}/wardrobe-items/image",
            files={"file": ("look.gif", b"GIF89a", "image/gif")},
        )
        assert invalid_type.status_code == 422
        assert invalid_type.json()["code"] == "VALIDATION_ERROR"
        errors = invalid_type.json()["details"]["errors"]
        assert errors and errors[0]["loc"] == ["body", "file"]

        empty = client.post(
            f"{_BASE}/wardrobe-items/image",
            files={"file": ("look.png", b"", "image/png")},
        )
        assert empty.status_code == 422
        assert empty.json()["details"]["errors"][0]["loc"] == ["body", "file"]

        oversize = client.post(
            f"{_BASE}/wardrobe-items/image",
            files={"file": ("look.png", b"x" * 17, "image/png")},
        )
        assert oversize.status_code == 422
        assert "大小限制" in oversize.json()["message"]
        assert oversize.json()["details"]["errors"][0]["loc"] == ["body", "file"]

    # 结构校验要求真实可解码图片，单独使用正常上限验证合法 WebP 可通过
    with client_factory(upload_dir=str(tmp_path / "uploads")) as client:
        accepted = client.post(
            f"{_BASE}/wardrobe-items/image",
            files={"file": ("small.webp", _make_image("WEBP"), "image/webp")},
        )
        assert accepted.status_code == 200
        assert accepted.json()["imageUrl"].endswith(".webp")


def test_wardrobe_image_upload_rejects_fake_magic_content(client_factory, tmp_path):
    upload_dir = tmp_path / "uploads"
    with client_factory(upload_dir=str(upload_dir)) as client:
        fake = client.post(
            f"{_BASE}/wardrobe-items/image",
            files={"file": ("fake.png", b"<script>alert(1)</script>", "image/png")},
        )
        assert fake.status_code == 422
        assert "图片格式不符" in fake.json()["message"]
        assert fake.json()["details"]["errors"][0]["loc"] == ["body", "file"]

        mismatched = client.post(
            f"{_BASE}/wardrobe-items/image",
            files={"file": ("look.png", b"\xff\xd8\xff\xe0", "image/png")},
        )
        assert mismatched.status_code == 422
        assert not any(path.is_file() for path in upload_dir.rglob("*"))


def test_wardrobe_image_upload_deduplicates_same_content(client_factory, tmp_path):
    upload_dir = tmp_path / "uploads"
    content = _make_image("JPEG")
    with client_factory(upload_dir=str(upload_dir)) as client:
        first = client.post(
            f"{_BASE}/wardrobe-items/image",
            files={"file": ("look.jpg", content, "image/jpeg")},
        )
        second = client.post(
            f"{_BASE}/wardrobe-items/image",
            files={"file": ("again.jpeg", content, "image/jpeg")},
        )
        assert first.status_code == 200, first.text
        assert second.status_code == 200, second.text
        assert second.json()["imageUrl"] == first.json()["imageUrl"]
        assert second.json()["imageHash"] == first.json()["imageHash"]
        files = [path for path in upload_dir.rglob("*") if path.is_file()]
        assert len(files) == 1
        assert files[0].read_bytes() == content


def test_wardrobe_image_url_rejects_unsafe_schemes(api_client):
    for bad in (
        "javascript:alert(1)",
        "data:image/png;base64,AAAA",
        "http://cdn.example.com/a.png",
        "/uploads/../secret.png",
    ):
        response = _create_item(api_client, name="坏图片", imageUrl=bad)
        assert response.status_code == 422, bad

    valid = _create_item(api_client, name="站内图片", imageUrl="/uploads/wardrobe/2026/12/a.png")
    assert valid.status_code == 201
    assert valid.json()["imageUrl"] == "/uploads/wardrobe/2026/12/a.png"

    intent = _create_intent(api_client, imageUrl="javascript:alert(1)")
    assert intent.status_code == 422


def test_wardrobe_image_upload_respects_module_switch(client_factory, tmp_path):
    with client_factory(upload_dir=str(tmp_path / "uploads")) as client:
        client.patch(f"{_BASE}/settings", json={"modules": {"wardrobe": False}})
        response = client.post(
            f"{_BASE}/wardrobe-items/image",
            files={"file": ("look.png", b"png-bytes", "image/png")},
        )
        assert response.status_code == 409
        assert response.json()["code"] == "MODULE_DISABLED"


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
    assert body["persona"] == "DIRECT"
    assert body["workHours"] == 19.0

    defaulted = api_client.post(
        f"{_BASE}/purchase-intents/{intent['id']}/persuasion",
        json={},
    )
    assert defaulted.status_code == 200
    assert defaulted.json()["persona"] == "RATIONAL"


def test_intent_module_switch_returns_409(api_client):
    api_client.patch(f"{_BASE}/settings", json={"modules": {"intents": False}})
    response = api_client.get(f"{_BASE}/purchase-intents")
    assert response.status_code == 409
    assert response.json()["code"] == "MODULE_DISABLED"


def test_intent_price_must_be_strict_integer(api_client):
    assert _create_intent(api_client, price=189900.0).status_code == 422
    assert _create_intent(api_client, price=0).status_code == 422
