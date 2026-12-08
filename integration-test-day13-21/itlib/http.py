"""轻量 HTTP 客户端：统一超时、错误包装、端点缺失识别。

刻意不封装重试：财务接口重试会造成重复写入，重试策略应在用例层显式决定。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

MISSING_STATUS = (404, 405, 501)


class ServiceUnavailable(RuntimeError):
    """服务未启动或不可达（用于把联网用例转为 skip）。"""


@dataclass
class Response:
    status: int
    headers: dict[str, str]
    body: Any
    text: str
    elapsed_ms: float
    request_line: str

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    @property
    def missing(self) -> bool:
        """端点未实现（404/405/501）——用于「模块尚未交付」的 skip 判定。"""
        return self.status in MISSING_STATUS

    def json(self) -> Any:
        if self.body is None:
            raise AssertionError(f"{self.request_line} 未返回 JSON（status={self.status}）")
        return self.body

    def __repr__(self) -> str:  # pragma: no cover - 调试辅助
        return f"<Response {self.request_line} {self.status} {self.elapsed_ms:.0f}ms>"


class ApiClient:
    def __init__(self, base_url: str, *, timeout: float = 15.0, token: str | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        # 根地址（去掉 /api/v1 前缀），用于 /openapi.json、/docs 等非 API 路径
        self.root_url = self.base_url.split("/api/")[0]
        self._client = httpx.Client(
            base_url=self.base_url,
            timeout=timeout,
            trust_env=False,  # 本地回环不应走系统代理
            headers={"Authorization": f"Bearer {token}"} if token else {},
        )

    # ------------------------------------------------------------------ 基础请求
    def request(self, method: str, path: str, **kwargs: Any) -> Response:
        kwargs.setdefault("follow_redirects", False)
        try:
            raw = self._client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise ServiceUnavailable(f"{method} {path} 请求失败：{exc}") from exc

        body: Any = None
        text = raw.text
        if text:
            try:
                body = raw.json()
            except ValueError:
                body = None
        return Response(
            status=raw.status_code,
            headers={key.lower(): value for key, value in raw.headers.items()},
            body=body,
            text=text,
            elapsed_ms=raw.elapsed.total_seconds() * 1000,
            request_line=f"{method} {path}",
        )

    def get(self, path: str, **kwargs: Any) -> Response:
        return self.request("GET", path, **kwargs)

    def post(self, path: str, **kwargs: Any) -> Response:
        return self.request("POST", path, **kwargs)

    def patch(self, path: str, **kwargs: Any) -> Response:
        return self.request("PATCH", path, **kwargs)

    def delete(self, path: str, **kwargs: Any) -> Response:
        return self.request("DELETE", path, **kwargs)

    # ------------------------------------------------------------------ 便捷方法
    def health(self) -> Response:
        return self.get("/health")

    def root_get(self, path: str) -> Response:
        """访问不带 /api/v1 前缀的路径（如 /openapi.json、/docs）。"""
        return self.get(f"{self.root_url}{path}")

    def upload(
        self,
        path: str,
        *,
        field: str,
        filename: str,
        content: bytes,
        content_type: str = "application/octet-stream",
        data: dict[str, str] | None = None,
    ) -> Response:
        files = {field: (filename, content, content_type)}
        return self.post(path, files=files, data=data or {})

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "ApiClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()