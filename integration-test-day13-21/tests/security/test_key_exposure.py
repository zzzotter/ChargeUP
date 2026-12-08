"""[TC-SEC-20..23] 密钥保护（AC-E-03 / TD-K-06）。

范围：后端响应与 OpenAPI、前端源码硬编码、示例配置。
原则：密钥只能来自后端环境变量；任何位置出现形如 sk-xxxx 的字面量即失败。
"""

from __future__ import annotations

import re

import pytest

from itlib.contract import ENDPOINTS
from itlib.factories import create_intent
from itlib.http import ApiClient
from itlib.validators import assert_no_secret

pytestmark = pytest.mark.security

_SECRET_PATTERN = re.compile(r"sk-[A-Za-z0-9_-]{8,}")
_SCAN_SUFFIXES = {".ts", ".tsx", ".js", ".jsx", ".json", ".env", ".example", ".md", ".py"}
_SKIP_DIRS = {"node_modules", ".next", ".git", "dist", "build", "__pycache__"}


def _iter_source_files(root):
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in _SKIP_DIRS for part in path.parts):
            continue
        if path.suffix.lower() in _SCAN_SUFFIXES or path.name.startswith(".env"):
            yield path


@pytest.mark.security
def test_openapi_has_no_secret(api: ApiClient):
    """[TC-SEC-20] AC-E-03 密钥保护：OpenAPI 文档不得出现密钥特征串。"""
    response = api.root_get("/openapi.json")
    if response.missing:
        pytest.skip("OpenAPI 未开启（DOCS_ENABLED=false）")
    assert response.status == 200
    assert_no_secret(response.text)


@pytest.mark.security
def test_api_responses_have_no_secret(api: ApiClient, cleanup, unique):
    """[TC-SEC-21] AC-E-03 密钥保护：设置/意图/劝阻响应体不得回显密钥。"""
    for path in (ENDPOINTS["settings"], ENDPOINTS["intent_list"]):
        response = api.get(path)
        if response.missing:
            continue
        assert response.ok, f"{path} 异常：{response.status}"
        assert_no_secret(response.text)

    intent = create_intent(api, cleanup, item_name=unique("IT-密钥"), price=1000)
    persuasion = api.post(ENDPOINTS["intent_persuasion"].format(id=intent["id"]), json={"persona": "DIRECT"})
    if not persuasion.missing and persuasion.ok:
        assert_no_secret(persuasion.text)


@pytest.mark.security
def test_web_source_has_no_hardcoded_key(web_dir):
    """[TC-SEC-22] AC-E-03 密钥保护：前端源码/配置不得硬编码 sk- 密钥。"""
    offenders = []
    for path in _iter_source_files(web_dir):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if _SECRET_PATTERN.search(text):
            offenders.append(str(path))
    assert not offenders, f"前端源码疑似硬编码密钥：{offenders}"


@pytest.mark.security
def test_repo_env_example_has_no_real_key(repo_root):
    """[TC-SEC-23] AC-E-03 密钥保护：示例配置不得填入真实密钥（仅检查密钥类变量）。"""
    examples = list(repo_root.glob("**/.env.example"))
    if not examples:
        pytest.skip("未找到 .env.example")

    # 只检查“密钥类变量 + 值不像占位符”的组合；BASE_URL/MODEL/PASSWORD 占位文案不算泄露
    key_var = re.compile(r"^\s*[A-Z0-9_]*(?:KEY|TOKEN|SECRET)[A-Z0-9_]*\s*=", re.IGNORECASE)
    placeholder = re.compile(
        r"^(<.*>|\$\{.*\}|#.*|)$|(change|example|placeholder|your[-_]|dummy|sample|password|secret|token|xxx|\*\*\*)",
        re.IGNORECASE,
    )
    offenders = []
    for path in examples:
        text = path.read_text(encoding="utf-8", errors="ignore")
        if _SECRET_PATTERN.search(text):
            offenders.append(f"{path}: 含 sk- 字面量")
        for line in text.splitlines():
            if not key_var.match(line):
                continue
            value = line.split("=", 1)[1].strip().strip("\"'")
            if placeholder.search(value):
                continue
            if len(value) >= 12:
                offenders.append(f"{path}: {line.split('=', 1)[0].strip()}=***")
    assert not offenders, f"示例配置疑似包含真实密钥：{offenders}"