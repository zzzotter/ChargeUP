from __future__ import annotations

import os
import tempfile
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

# `app.main` 在导入时就会装配一次应用，并创建图片上传目录（BE-04）。
# 测试环境把它指到系统临时目录，避免往仓库里写 uploads/。
os.environ.setdefault(
    "UPLOADS_DIR", os.path.join(tempfile.gettempdir(), "ledger-guard-test-uploads")
)

from app.config import Settings
from app.main import create_app


@contextmanager
def build_client(**overrides):
    """独立内存库 + 可选配置覆盖，用于鉴权/上传上限等场景。"""
    raise_server_exceptions = overrides.pop("raise_server_exceptions", True)
    config = {
        "database_url": "sqlite+pysqlite://",
        "timezone": "Asia/Shanghai",
        "seed_on_startup": True,
        "create_schema_on_startup": True,
        # 图片上传目录同样指到临时目录：测试不写仓库、也不依赖仓库可写
        "uploads_dir": os.path.join(tempfile.gettempdir(), "ledger-guard-test-uploads"),
    }
    config.update(overrides)
    settings = Settings(**config)
    app = create_app(settings)
    with TestClient(app, raise_server_exceptions=raise_server_exceptions) as client:
        yield client


@pytest.fixture()
def api_client():
    """每个用例独立的内存库，启动时建表并播种默认分类/词库。"""
    with build_client() as client:
        yield client


@pytest.fixture()
def client_factory():
    return build_client
