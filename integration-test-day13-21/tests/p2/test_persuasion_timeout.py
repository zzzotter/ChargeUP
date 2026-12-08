"""[TC-P2-45..46] AI 超时降级（第 18 天，slow）。

契约（AC-D-05 / §7.2）：DeepSeek 调用超时 8 秒则降级为模板文案，不阻塞前端、不报错中断。
断言：HTTP 200、耗时 ≤ 8s + 容差、text 非空、degraded 为布尔；未配置密钥时应为模板降级。
"""

from __future__ import annotations

import os

import pytest

from itlib.contract import AI_TIMEOUT_SECONDS, ENDPOINTS
from itlib.factories import create_intent
from itlib.http import ApiClient

pytestmark = [pytest.mark.p2, pytest.mark.slow]

TOLERANCE_SECONDS = 1.5


@pytest.mark.p2
@pytest.mark.slow
def test_persuasion_returns_within_timeout(api: ApiClient, cleanup, unique):
    """[TC-P2-45] AC-D-05 超时策略：劝阻调用在 8s（+容差）内返回，且不返回 5xx。"""
    intent = create_intent(api, cleanup, item_name=unique("IT-超时"), price=13000)
    response = api.post(ENDPOINTS["intent_persuasion"].format(id=intent["id"]), json={"persona": "DIRECT"})
    if response.missing:
        pytest.skip("劝阻端点未实现（第 18 天交付）")

    elapsed_seconds = response.elapsed_ms / 1000
    assert response.status == 200, (
        f"超时应降级为 200，实际 {response.status}：{response.text[:300]}"
    )
    assert elapsed_seconds <= AI_TIMEOUT_SECONDS + TOLERANCE_SECONDS, (
        f"响应耗时 {elapsed_seconds:.2f}s 超过 {AI_TIMEOUT_SECONDS}s + {TOLERANCE_SECONDS}s 容差"
    )
    body = response.json()
    assert isinstance(body.get("degraded"), bool), "degraded 必须是布尔值"
    assert body.get("text", "").strip(), "降级也必须返回模板文案"


@pytest.mark.p2
@pytest.mark.slow
def test_degraded_when_ai_not_configured(api: ApiClient, cleanup, unique):
    """[TC-P2-46] AC-D-05 降级标记：未配置密钥时 degraded=true（模板文案兜底）。"""
    configured = os.getenv("IT_AI_KEY_CONFIGURED", "false").lower() in {"1", "true", "yes"}
    if configured:
        pytest.skip("本环境已配置 AI 密钥：预期走真实调用，降级标记由 TD-J-04 的故障注入覆盖")

    intent = create_intent(api, cleanup, item_name=unique("IT-模板"), price=9900)
    response = api.post(ENDPOINTS["intent_persuasion"].format(id=intent["id"]), json={"persona": "GENTLE"})
    if response.missing:
        pytest.skip("劝阻端点未实现（第 18 天交付）")
    assert response.status == 200, response.text[:300]

    body = response.json()
    assert body.get("degraded") is True, "未配置密钥时应返回模板降级（degraded=true）"
    assert "sk-" not in body.get("text", "").lower(), "降级文案中不得出现密钥特征串"