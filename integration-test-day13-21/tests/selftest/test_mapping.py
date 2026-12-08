"""[TC-SELF-40..43] 映射门禁：保证每个验收项都有用例、每个用例都有编号与验收项。

这些断言让“漏写用例”“编号重复”“验收项无人认领”在离线阶段就暴露。
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

TESTS_DIR = Path(__file__).resolve().parents[1]
REQUIRED_AC = {
    "AC-C-01",
    "AC-C-02",
    "AC-C-03",
    "AC-C-04",
    "AC-D-01",
    "AC-D-02",
    "AC-D-03",
    "AC-D-04",
    "AC-D-05",
    "AC-D-06",
    "AC-D-07",
    "AC-E-06",
    "AC-E-07",
}
_TAG_RE = re.compile(r"\[(TC-[A-Z0-9-]+)\]")
_AC_RE = re.compile(r"AC-[A-F]-\d{2}")


def _business_test_files() -> list[Path]:
    return sorted(
        path
        for path in TESTS_DIR.rglob("test_*.py")
        if "selftest" not in path.parts
    )


def _test_functions():
    for path in _business_test_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                yield path, node


@pytest.mark.offline
def test_business_tests_exist():
    """[TC-SELF-40] AC-F-09 第 13–21 天用例：业务测试文件必须存在且不少于 12 个。"""
    files = _business_test_files()
    assert len(files) >= 12, f"业务测试文件仅 {len(files)} 个：{[p.name for p in files]}"


@pytest.mark.offline
def test_every_test_has_tc_id_and_acceptance_ref():
    """[TC-SELF-41] AC-F-09 用例质量：每个 test_ 函数必须有 [TC-] 编号与 AC 引用。"""
    missing = []
    for path, node in _test_functions():
        doc = ast.get_docstring(node) or ""
        problems = []
        if not _TAG_RE.search(doc):
            problems.append("缺 [TC-xxx] 编号")
        if not _AC_RE.search(doc):
            problems.append("缺 AC 引用")
        if problems:
            missing.append(f"{path.name}::{node.name}（{'/'.join(problems)}）")
    assert not missing, "以下用例未满足编号/验收项要求：\n" + "\n".join(missing)


@pytest.mark.offline
def test_tc_ids_are_unique():
    """[TC-SELF-42] AC-F-09 用例质量：TC 编号全局唯一，便于缺陷追溯。"""
    seen: dict[str, str] = {}
    duplicates = []
    for path, node in _test_functions():
        doc = ast.get_docstring(node) or ""
        for tag in _TAG_RE.findall(doc):
            if tag in seen:
                duplicates.append(f"{tag}: {seen[tag]} 与 {path.name}::{node.name}")
            else:
                seen[tag] = f"{path.name}::{node.name}"
    assert not duplicates, "TC 编号重复：\n" + "\n".join(duplicates)


@pytest.mark.offline
def test_required_acceptance_items_are_covered():
    """[TC-SELF-43] AC-C/AC-D/AC-E-06/07 全覆盖：每个验收项至少一个用例引用。"""
    covered: set[str] = set()
    for path, node in _test_functions():
        covered.update(_AC_RE.findall(ast.get_docstring(node) or ""))
    missing = sorted(REQUIRED_AC - covered)
    assert not missing, f"以下验收项没有任何用例覆盖：{missing}"