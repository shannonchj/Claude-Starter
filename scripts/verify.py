#!/usr/bin/env python3
"""claude-starter 自身的 Quality Gate：CI、README 與開發流程都只呼叫這支腳本。

用法：uv run python scripts/verify.py <task>

    test               全部 pytest
    lint               ruff check（只檢查，不修改）
    format-check       ruff format --check（只檢查，不修改）
    validate-template  模板結構、skill / agent contract、Quality Gate 介面測試
    verify             依序執行 format-check、lint、validate-template、test，全部跑完後印摘要

環境變數：
    VERIFY_SKIP  逗號分隔要排除的 task（測試本腳本時用 test 避免遞迴）；被排除者顯示 NOT RUN，不顯示 PASS
    VERIFY_ROOT  執行目錄（預設為 repo 根目錄）
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get("VERIFY_ROOT") or Path(__file__).resolve().parents[1])
TEMPLATE_TESTS = [
    "tests/test_template_structure.py",
    "tests/test_skill_contracts.py",
    "tests/test_quality_gate.py",
    "tests/test_agents.py",
    "tests/test_agent_docs.py",
    "tests/test_mcp.py",
    "tests/test_skill_evals.py",
]
ORDER = ["format-check", "lint", "validate-template", "test"]


def ruff(*args):
    exe = shutil.which("ruff")
    if exe is None:
        return None
    return [exe, *args]


def command(task):
    if task == "test":
        return [sys.executable, "-m", "pytest", "-q", "-rxs"]
    if task == "validate-template":
        return [sys.executable, "-m", "pytest", "-q", *TEMPLATE_TESTS]
    if task == "lint":
        return ruff("check", ".")
    if task == "format-check":
        return ruff("format", "--check", ".")
    raise ValueError(task)


def run(task):
    """回傳 PASS / FAIL / NOT RUN。"""
    skipped = {t.strip() for t in os.environ.get("VERIFY_SKIP", "").split(",") if t.strip()}
    if task in skipped:
        print(f"{task}: NOT RUN (VERIFY_SKIP)", flush=True)
        return "NOT RUN"
    cmd = command(task)
    if cmd is None:
        print("缺少工具：ruff（執行 uv sync --group dev）", flush=True)
        print(f"{task}: FAIL (missing tool)", flush=True)
        return "FAIL"
    shown = " ".join(Path(c).name if i == 0 else c for i, c in enumerate(cmd))
    print(f"$ {shown}", flush=True)
    result = subprocess.run(cmd, cwd=ROOT, check=False)
    status = "PASS" if result.returncode == 0 else "FAIL"
    print(f"{task}: {status} (exit {result.returncode})", flush=True)
    return status


def use_utf8_stdio():
    """Windows 上 stdout 導向 pipe（例如 CI）時預設是 cp1252，印中文會丟 UnicodeEncodeError。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def main(argv=None):
    use_utf8_stdio()
    parser = argparse.ArgumentParser(prog="verify.py", description="claude-starter Quality Gate")
    parser.add_argument(
        "task", choices=["test", "lint", "format-check", "validate-template", "verify"]
    )
    args = parser.parse_args(argv)

    if args.task != "verify":
        return 0 if run(args.task) == "PASS" else 1

    results = {task: run(task) for task in ORDER}
    print("\n== 摘要 ==")
    for task, status in results.items():
        print(f"{task}: {status}")
    print("type-check: NOT CONFIGURED（Starter 未設定型別檢查）")
    return 1 if "FAIL" in results.values() else 0


if __name__ == "__main__":
    sys.exit(main())
