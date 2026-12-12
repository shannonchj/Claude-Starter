#!/usr/bin/env python3
"""PostToolUse hook (Edit/MultiEdit/Write)：Claude 編輯 .py / .pyi 檔後自動執行 `ruff format`。

- 只做格式化；`ruff check --fix` 會改程式行為，不在每次編輯後自動執行，改由明確的 lint 指令處理
- 範圍：只處理專案目錄內的檔案（`CLAUDE_PROJECT_DIR`，沒有時用輸入的 `cwd`；兩者都沒有就不處理）；
  路徑中有 `.claude`、`.github`、`.venv`、`venv`、`node_modules`、`site-packages` 時不處理
  （`.claude/`、`.github/` 由 claude-starter 管理，不套用專案的 ruff 設定）
- 在專案目錄執行（讀得到專案的 ruff 設定）；`uv run --no-sync`，不因格式化而建立 venv 或安裝依賴
- ruff 失敗或逾時：exit 2，stderr 會顯示給 Claude（PostToolUse 無法撤銷已完成的編輯）
- 找不到 uv / ruff，或 ruff 不在專案依賴中（uv 回報 Failed to spawn）：exit 0，以 additionalContext 告知 Claude 未格式化
- 格式化非安全控制，輸入無法解析時不做任何事（fail-open）
- 以子程序呼叫 ruff 不經過 Claude 的 Edit/Write 工具，不會再次觸發本 hook
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

SUFFIXES = (".py", ".pyi")
EXCLUDED_DIRS = {".claude", ".github", ".venv", "venv", "node_modules", "site-packages"}


def use_utf8_stdout():
    """PYTHONIOENCODING 會蓋過 -X utf8；stdout 不是 UTF-8 時印中文會 crash。"""
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass


def timeout_seconds() -> float:
    try:
        return float(os.environ.get("CLAUDE_STARTER_RUFF_TIMEOUT", "30"))
    except ValueError:
        return 30.0


def project_dir(data: dict):
    """專案目錄：CLAUDE_PROJECT_DIR，其次是 hook 輸入的 cwd；都沒有時回傳 None。"""
    for candidate in (os.environ.get("CLAUDE_PROJECT_DIR"), data.get("cwd")):
        if isinstance(candidate, str) and candidate:
            return Path(candidate)
    return None


def project_relative(path: str, root: Path):
    """path 在專案目錄內、且不在排除目錄中時，回傳相對於專案目錄的路徑；否則回傳 None。

    Python 3.9 沒有 Path.is_relative_to，用 relative_to + ValueError 判斷。
    """
    try:
        root = root.resolve()
        target = (root / path).resolve()
        rel = target.relative_to(root)
    except (OSError, RuntimeError, ValueError):
        return None
    if any(part in EXCLUDED_DIRS for part in rel.parts):
        return None
    return rel


def not_formatted(message: str):
    print(
        json.dumps(
            {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": message}},
            ensure_ascii=False,
        )
    )
    sys.exit(0)


def report(message: str):
    print(message, file=sys.stderr)
    sys.exit(2)


def main():
    use_utf8_stdout()
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, UnicodeDecodeError):
        sys.exit(0)
    tool_input = data.get("tool_input") if isinstance(data, dict) else None
    path = tool_input.get("file_path", "") if isinstance(tool_input, dict) else ""
    if not isinstance(path, str) or not path.endswith(SUFFIXES):
        sys.exit(0)
    root = project_dir(data)
    if root is None or not root.is_dir():
        sys.exit(0)
    rel = project_relative(path, root)
    if rel is None:
        sys.exit(0)
    target = str(rel)

    use_uv = bool(shutil.which("uv"))
    if use_uv:
        cmd = ["uv", "run", "--quiet", "--no-sync", "ruff", "format", target]
    elif shutil.which("ruff"):
        cmd = ["ruff", "format", target]
    else:
        not_formatted(f"未安裝 ruff（也找不到 uv），{path} 沒有自動格式化")

    limit = timeout_seconds()
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=limit, check=False, cwd=str(root)
        )
    except subprocess.TimeoutExpired:
        report(f"ruff format 逾時（{limit:g} 秒）：{path}")
    except OSError as e:
        report(f"ruff format 無法執行：{e}")
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        spawn = [line for line in detail.splitlines() if "failed to spawn" in line.lower()]
        if use_uv and spawn:
            not_formatted(
                f"ruff 不在專案依賴中（uv：{spawn[0].strip()}），{path} 沒有自動格式化；"
                "需要時建議 `uv add --dev ruff`（新增依賴先詢問使用者）"
            )
        report(f"ruff format 失敗（exit {result.returncode}）：{path}\n{detail}")
    sys.exit(0)


if __name__ == "__main__":
    main()
