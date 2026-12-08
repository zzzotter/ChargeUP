"""测试数据装载：JSON 与用例分离，便于扩充与复用。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class DataStore:
    def __init__(self, data_dir: Path) -> None:
        self._dir = data_dir
        self._cache: dict[str, Any] = {}

    def path(self, name: str) -> Path:
        candidate = self._dir / (name if name.endswith(".json") else f"{name}.json")
        assert candidate.exists(), f"测试数据文件不存在：{candidate}"
        return candidate

    def load(self, name: str) -> Any:
        key = name if name.endswith(".json") else f"{name}.json"
        if key not in self._cache:
            with self.path(key).open(encoding="utf-8") as handle:
                self._cache[key] = json.load(handle)
        return self._cache[key]

    def cases(self, name: str, key: str = "cases") -> list[dict[str, Any]]:
        payload = self.load(name)
        assert isinstance(payload, dict) and key in payload, f"{name} 缺少 {key} 数组"
        cases = payload[key]
        assert isinstance(cases, list) and cases, f"{name}.{key} 必须是非空数组"
        return cases