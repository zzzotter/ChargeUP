"""pytest 全局配置：运行参数、服务探测、数据夹具、清理与设置沙箱。

跳过语义见 README §4：未交付/未实现 → skip（带原因）；契约明确且已实现 → fail。
"""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import Any, Iterator

import pytest

from itlib.contract import ENDPOINTS
from itlib.fixtures import DataStore
from itlib.http import ApiClient, ServiceUnavailable

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"


# --------------------------------------------------------------------- 命令行参数
def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--base-url",
        action="store",
        default=os.getenv("IT_BASE_URL", ""),
        help="后端基地址（含 /api/v1）；留空则联网用例全部 skip",
    )
    parser.addoption(
        "--web-dir",
        action="store",
        default=os.getenv("IT_WEB_DIR", ""),
        help="前端源码目录；用于 OCR 隔离与密钥静态检查",
    )
    parser.addoption(
        "--upload-endpoint",
        action="store",
        default=os.getenv("IT_IMAGE_UPLOAD_ENDPOINT", ""),
        help="图片上传端点（契约缺口 R-13）；留空则上传类用例 skip",
    )
    parser.addoption(
        "--upload-field",
        action="store",
        default=os.getenv("IT_IMAGE_UPLOAD_FIELD", "file"),
        help="multipart 字段名",
    )
    parser.addoption(
        "--clock-endpoint",
        action="store",
        default=os.getenv("IT_CLOCK_ENDPOINT", ""),
        help="可控时钟端点（48h 边界用例）；留空则相关用例 skip",
    )
    parser.addoption("--run-slow", action="store_true", help="运行 slow 标记用例（AI 8s、性能）")
    parser.addoption("--api-token", action="store", default=os.getenv("IT_API_TOKEN", ""), help="可选 Bearer 令牌")


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "offline: 不依赖交付物")
    config.addinivalue_line("markers", "contract: 契约测试")
    config.addinivalue_line("markers", "p1: 物品档案")
    config.addinivalue_line("markers", "p2: 购买意图")
    config.addinivalue_line("markers", "security: 安全")
    config.addinivalue_line("markers", "ui: 前端/OCR")
    config.addinivalue_line("markers", "e2e: 端到端回归")
    config.addinivalue_line("markers", "slow: 慢用例")


def pytest_report_header(config: pytest.Config) -> list[str]:
    base = config.getoption("--base-url") or "(未配置，联网用例将 skip)"
    return [f"integration-test: base-url={base}", f"data-dir={DATA_DIR}"]


# --------------------------------------------------------------------- 慢用例门禁
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("--run-slow"):
        return
    skip = pytest.mark.skip(reason="慢用例需 --run-slow（AI 8 秒超时 / 性能基准）")
    for item in items:
        if "slow" in item.keywords:
            item.add_marker(skip)


# --------------------------------------------------------------------- 基础夹具
@pytest.fixture(scope="session")
def api(request: pytest.FixtureRequest) -> Iterator[ApiClient]:
    base = (request.config.getoption("--base-url") or "").strip()
    if not base:
        pytest.skip("未配置 --base-url / IT_BASE_URL：服务尚未交付（第 13 天起用例，交付后即可运行）")

    client = ApiClient(
        base,
        timeout=float(os.getenv("IT_TIMEOUT", "15")),
        token=request.config.getoption("--api-token") or None,
    )
    try:
        health = client.health()
    except ServiceUnavailable as exc:
        client.close()
        pytest.skip(f"服务不可达（{base}）：{exc}")

    if health.status != 200:
        client.close()
        pytest.skip(f"服务未就绪（{base}/health 返回 {health.status}）")

    yield client
    client.close()


@pytest.fixture(scope="session")
def data() -> DataStore:
    return DataStore(DATA_DIR)


@pytest.fixture(scope="session")
def web_dir(request: pytest.FixtureRequest) -> Path:
    raw = (request.config.getoption("--web-dir") or "").strip()
    if not raw:
        pytest.skip("未配置 --web-dir：前端源码未交付")
    path = Path(raw)
    if not path.is_absolute():
        path = (ROOT / path).resolve()
    if not path.is_dir():
        pytest.skip(f"前端目录不存在：{path}")
    return path


@pytest.fixture(scope="session")
def upload(request: pytest.FixtureRequest) -> dict[str, str]:
    endpoint = (request.config.getoption("--upload-endpoint") or "").strip()
    if not endpoint:
        pytest.skip(
            "契约缺口 R-13：冻结契约未定义图片上传端点；"
            "交付后请用 --upload-endpoint 指定（如 /wardrobe-items/images）"
        )
    return {"endpoint": endpoint, "field": request.config.getoption("--upload-field") or "file"}


@pytest.fixture(scope="session")
def clock(request: pytest.FixtureRequest) -> dict[str, str]:
    endpoint = (request.config.getoption("--clock-endpoint") or "").strip()
    if not endpoint:
        pytest.skip(
            "契约缺口：无可控时钟端点，48h 边界（47:59:59 / 48:00:00）无法精确断言；"
            "后端提供测试时钟后用 --clock-endpoint 指定"
        )
    return {"endpoint": endpoint}


@pytest.fixture(scope="session")
def run_slow(request: pytest.FixtureRequest) -> bool:
    return bool(request.config.getoption("--run-slow"))


# --------------------------------------------------------------------- 用例辅助
@pytest.fixture()
def unique() -> Any:
    """唯一后缀，避免并行/重复执行时互相污染。"""
    return lambda prefix="IT": f"{prefix}-{uuid.uuid4().hex[:8]}"


@pytest.fixture()
def cleanup(api: ApiClient) -> Iterator[list[Any]]:
    """登记清理动作，用例结束逆序执行；清理失败不掩盖主断言。"""
    actions: list[Any] = []
    yield actions
    for action in reversed(actions):
        try:
            action()
        except Exception:  # noqa: BLE001 - 清理失败不应改变用例结论
            pass


@pytest.fixture()
def settings_sandbox(api: ApiClient) -> Iterator[dict[str, Any]]:
    """读取并快照 /settings，结束时恢复，避免模块开关/人设污染后续用例。"""

    response = api.get(ENDPOINTS["settings"])
    if response.missing:
        pytest.skip("设置接口未实现（第 18 天交付）")
    assert response.ok, f"GET /settings 失败：{response.status} {response.text[:200]}"
    snapshot = response.json()
    yield snapshot

    restore: dict[str, Any] = {}
    for key in ("hourlyRate", "persona", "modules"):
        if key in snapshot:
            restore[key] = snapshot[key]
    if restore:
        try:
            api.patch(ENDPOINTS["settings"], json=restore)
        except Exception:  # noqa: BLE001
            pass


@pytest.fixture(scope="session")
def repo_root() -> Path:
    """工作区根目录（integration-test 的上一级），供 OCR/密钥静态检查使用。"""
    return ROOT.parent


def dump(payload: Any) -> str:
    """断言失败时打印可读 JSON。"""
    return json.dumps(payload, ensure_ascii=False, indent=2)[:2000]