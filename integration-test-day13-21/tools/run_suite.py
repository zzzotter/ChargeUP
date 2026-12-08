#!/usr/bin/env python3
"""[TC-TOOL-01] 一键执行：拼装 pytest 参数、生成 junit、打印摘要。

用法：
    python tools/run_suite.py --base-url http://127.0.0.1:8000/api/v1 --web-dir ../web
    python tools/run_suite.py -m "p1 or p2" --run-slow
    python tools/run_suite.py --upload-endpoint /wardrobe-items/images
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_JUNIT = ROOT / "reports" / "junit.xml"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="ledger-guard 集成测试执行器")
    parser.add_argument("--base-url", default="", help="后端基地址（含 /api/v1）；留空则联网用例 skip")
    parser.add_argument("--web-dir", default="../web", help="前端源码目录（OCR/密钥静态检查）")
    parser.add_argument("--upload-endpoint", default="", help="图片上传端点（契约缺口 R-13）")
    parser.add_argument("--upload-field", default="file", help="multipart 字段名")
    parser.add_argument("--clock-endpoint", default="", help="可控时钟端点（48h 边界）")
    parser.add_argument("--api-token", default="", help="可选 Bearer 令牌")
    parser.add_argument("-m", "--marker", default="", help="pytest -m 表达式，如 'p1 or p2'")
    parser.add_argument("--run-slow", action="store_true", help="包含 slow 用例")
    parser.add_argument("--junit", default=str(DEFAULT_JUNIT), help="junit xml 输出路径")
    parser.add_argument("--extra", default="", help="附加 pytest 参数（原样透传，谨慎使用）")
    return parser.parse_args()


def build_command(args: argparse.Namespace) -> list[str]:
    command = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q"]
    if args.base_url:
        command.append(f"--base-url={args.base_url}")
    if args.web_dir:
        command.append(f"--web-dir={args.web_dir}")
    if args.upload_endpoint:
        command.append(f"--upload-endpoint={args.upload_endpoint}")
        command.append(f"--upload-field={args.upload_field}")
    if args.clock_endpoint:
        command.append(f"--clock-endpoint={args.clock_endpoint}")
    if args.api_token:
        command.append(f"--api-token={args.api_token}")
    if args.run_slow:
        command.append("--run-slow")
    if args.marker:
        command += ["-m", args.marker]
    junit = Path(args.junit)
    junit.parent.mkdir(parents=True, exist_ok=True)
    command.append(f"--junitxml={junit}")
    if args.extra:
        command += args.extra.split()
    return command


def summarize(junit_path: Path) -> None:
    if not junit_path.exists():
        print(f"未生成 junit：{junit_path}")
        return
    root = ET.parse(junit_path).getroot()
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    if suite is None:
        print("junit 结构异常：缺少 testsuite")
        return
    tests = int(suite.get("tests", 0))
    failures = int(suite.get("failures", 0))
    errors = int(suite.get("errors", 0))
    skipped = int(suite.get("skipped", 0))
    passed = tests - failures - errors - skipped
    print("=" * 60)
    print(f"用例 {tests} | 通过 {passed} | 失败 {failures} | 错误 {errors} | 跳过 {skipped}")
    print(f"junit: {junit_path}")
    print("=" * 60)
    if failures or errors:
        print("失败/错误明细：")
        for case in suite.iter("testcase"):
            for tag in ("failure", "error"):
                node = case.find(tag)
                if node is not None:
                    message = (node.get("message") or "").strip().splitlines()
                    print(f"  - {case.get('classname')}::{case.get('name')}")
                    if message:
                        print(f"      {message[0][:180]}")


def main() -> int:
    args = parse_args()
    command = build_command(args)
    print("执行：", " ".join(command[2:]))
    completed = subprocess.run(command, cwd=ROOT)
    summarize(Path(args.junit))
    return completed.returncode


if __name__ == "__main__":
    sys.exit(main())