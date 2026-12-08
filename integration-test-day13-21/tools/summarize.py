#!/usr/bin/env python3
"""[TC-TOOL-02] 验收汇总：junit + 用例标签 → Markdown 报告（第 21 天交付物模板）。

输出内容：
1. 总览（通过/失败/跳过）
2. 按模块（p1/p2/security/ui/e2e/contract）统计
3. 失败与跳过明细（含原因，便于分派）
4. AC-C/AC-D/AC-E-06/07 覆盖与结果矩阵
5. 遗留项模板（P0/P1/P2 完成范围）

用法：
    python tools/summarize.py --junit reports/junit.xml --out reports/summary.md
"""

from __future__ import annotations

import argparse
import ast
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = ROOT / "tests"
_TAG_RE = re.compile(r"\[(TC-[A-Z0-9-]+)\]")
_AC_RE = re.compile(r"AC-[A-F]-\d{2}")


def collect_tags() -> dict[str, dict[str, str]]:
    """测试函数名 → {tc, acs, doc}（用于把 junit 结果映射回验收项）。"""
    mapping: dict[str, dict[str, str]] = {}
    for path in TESTS_DIR.rglob("test_*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                doc = ast.get_docstring(node) or ""
                mapping[node.name] = {
                    "tc": (_TAG_RE.search(doc).group(1) if _TAG_RE.search(doc) else ""),
                    "acs": ",".join(sorted(set(_AC_RE.findall(doc)))),
                    "doc": doc.splitlines()[0] if doc else "",
                }
    return mapping


def base_name(name: str) -> str:
    """去掉参数化后缀：test_x[a-b] → test_x。"""
    return name.split("[", 1)[0]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成集成验收汇总")
    parser.add_argument("--junit", required=True, help="pytest junit xml")
    parser.add_argument("--out", default=str(ROOT / "reports" / "summary.md"))
    parser.add_argument("--release", default="P0/P1/P2 待标注", help="完成范围标注")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    junit_path = Path(args.junit)
    if not junit_path.exists():
        print(f"找不到 junit：{junit_path}")
        return 1

    tags = collect_tags()
    root = ET.parse(junit_path).getroot()
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    cases = list(suite.iter("testcase")) if suite is not None else []

    total = len(cases)
    failed, errored, skipped, passed = [], [], [], []
    for case in cases:
        name = base_name(case.get("name", ""))
        info = tags.get(name, {})
        row = {
            "file": (case.get("classname") or "").split(".")[-1],
            "name": case.get("name", ""),
            "tc": info.get("tc", ""),
            "acs": info.get("acs", ""),
            "doc": info.get("doc", ""),
        }
        failure = case.find("failure")
        error = case.find("error")
        skip = case.find("skipped")
        if failure is not None:
            row["message"] = (failure.get("message") or "")[:200]
            failed.append(row)
        elif error is not None:
            row["message"] = (error.get("message") or "")[:200]
            errored.append(row)
        elif skip is not None:
            row["message"] = (skip.get("message") or "").strip()[:200]
            skipped.append(row)
        else:
            passed.append(row)

    by_module: dict[str, dict[str, int]] = defaultdict(lambda: {"pass": 0, "fail": 0, "skip": 0})
    for row, key in [(r, "pass") for r in passed] + [(r, "fail") for r in failed + errored] + [(r, "skip") for r in skipped]:
        by_module[row["file"]][key] += 1

    ac_matrix: dict[str, dict[str, int]] = defaultdict(lambda: {"pass": 0, "fail": 0, "skip": 0})
    for row, key in [(r, "pass") for r in passed] + [(r, "fail") for r in failed + errored] + [(r, "skip") for r in skipped]:
        for ac in filter(None, row["acs"].split(",")):
            ac_matrix[ac][key] += 1

    lines: list[str] = []
    lines.append("# 集成测试验收汇总（自动生成）")
    lines.append("")
    lines.append(f"- junit：`{junit_path}`")
    lines.append(f"- 完成范围标注：{args.release}")
    lines.append("")
    lines.append("## 1 总览")
    lines.append("")
    lines.append("| 用例总数 | 通过 | 失败 | 错误 | 跳过 |")
    lines.append("| --- | --- | --- | --- | --- |")
    lines.append(f"| {total} | {len(passed)} | {len(failed)} | {len(errored)} | {len(skipped)} |")
    lines.append("")
    lines.append("## 2 按模块")
    lines.append("")
    lines.append("| 模块 | 通过 | 失败 | 跳过 |")
    lines.append("| --- | --- | --- | --- |")
    for module in sorted(by_module):
        stat = by_module[module]
        lines.append(f"| {module} | {stat['pass']} | {stat['fail']} | {stat['skip']} |")
    lines.append("")

    lines.append("## 3 失败明细")
    lines.append("")
    if failed or errored:
        lines.append("| TC | 用例 | 验收项 | 报错摘要 |")
        lines.append("| --- | --- | --- | --- |")
        for row in failed + errored:
            message = row.get("message", "").replace("|", "\\|").replace("\n", " ")
            lines.append(f"| {row['tc']} | {row['name']} | {row['acs']} | {message[:150]} |")
    else:
        lines.append("无失败用例。")
    lines.append("")

    lines.append("## 4 跳过明细（按原因）")
    lines.append("")
    reasons: dict[str, list[str]] = defaultdict(list)
    for row in skipped:
        reasons[row.get("message", "")[:80]].append(row["name"])
    if reasons:
        lines.append("| 原因 | 数量 | 用例示例 |")
        lines.append("| --- | --- | --- |")
        for reason, names in sorted(reasons.items(), key=lambda item: -len(item[1])):
            lines.append(f"| {reason.replace('|', '\\|')} | {len(names)} | {names[0]} |")
    else:
        lines.append("无跳过用例。")
    lines.append("")

    lines.append("## 5 验收项覆盖矩阵")
    lines.append("")
    lines.append("| 验收项 | 通过 | 失败 | 跳过 |")
    lines.append("| --- | --- | --- | --- |")
    for ac in sorted(ac_matrix):
        stat = ac_matrix[ac]
        lines.append(f"| {ac} | {stat['pass']} | {stat['fail']} | {stat['skip']} |")
    lines.append("")

    lines.append("## 6 遗留项（人工补充）")
    lines.append("")
    lines.append("| 编号 | 描述 | 严重度 | 责任方 | 计划 |")
    lines.append("| --- | --- | --- | --- | --- |")
    lines.append("| — | — | — | — | — |")
    lines.append("")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"已生成：{out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())