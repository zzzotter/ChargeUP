"""[TC-P1-35..36] 即时正向反馈开关（AC-C-03）。

契约未定义独立反馈端点（P1 展示能力），因此只能验证“关闭后不影响记账主流程”
以及开关状态可持久化；文案随机性属前端人工检查（见 docs/04-manual-checklists.md）。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from itlib.contract import ENDPOINTS
from itlib.http import ApiClient

pytestmark = pytest.mark.p1


def _create_transaction(api: ApiClient, cleanup, unique: str) -> None:
    payload = {
        "merchant": unique,
        "amount": 1234,
        "direction": "EXPENSE",
        "occurredAt": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
    }
    response = api.post("/transactions", json=payload)
    assert response.status == 201, f"关闭反馈后记账失败：{response.status} {response.text[:300]}"
    cleanup.append(lambda: api.delete(f"/transactions/{response.json()['id']}"))


@pytest.mark.p1
def test_feedback_off_does_not_break_bookkeeping(api: ApiClient, settings_sandbox, cleanup, unique):
    """[TC-P1-35] AC-C-03 关闭反馈：记账主流程仍成功（201）。"""
    response = api.patch(ENDPOINTS["settings"], json={"modules": {"feedback": False}})
    if response.missing:
        pytest.skip("设置端点未实现（第 18 天交付）")
    assert response.status == 200, response.text[:300]
    assert response.json()["modules"]["feedback"] is False

    _create_transaction(api, cleanup, f"IT-反馈关闭-{unique('记账')}")


@pytest.mark.p1
def test_feedback_flag_persisted(api: ApiClient, settings_sandbox):
    """[TC-P1-36] AC-C-03 开关持久化：重新读取仍为关闭。"""
    api.patch(ENDPOINTS["settings"], json={"modules": {"feedback": False}})
    current = api.get(ENDPOINTS["settings"])
    assert current.status == 200
    assert current.json()["modules"]["feedback"] is False