#!/usr/bin/env python3
"""PostToolUse hook (Edit/MultiEdit/Write)：Claude 編輯 .py / .pyi 檔後自動執行 `ruff format`。

- 只做格式化；`ruff check --fix` 會改程式行為，不在每次編輯後自動執行，改由明確的 lint 指令處理
- ruff 失敗或逾時：exit 2，stderr 會顯示給 Claude（PostToolUse 無法撤銷已完成的編輯）
- 找不到 uv / ruff：exit 0，以 additionalContext 告知 Claude 未格式化
- 格式化非安全控制，輸入無法解析時不做任何事（fail-open）
- 以子程序呼叫 ruff 不經過 Claude 的 Edit/Write 工具，不會再次觸發本 hook
"""

import json
import os
import shutil
import subprocess
import sys

SUFFIXES = (".py", ".pyi")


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

    if shutil.which("uv"):
        cmd = ["uv", "run", "--quiet", "ruff", "format", path]
    elif shutil.which("ruff"):
        cmd = ["ruff", "format", path]
    else:
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PostToolUse",
                        "additionalContext": f"未安裝 ruff（也找不到 uv），{path} 沒有自動格式化",
                    }
                },
                ensure_ascii=False,
            )
        )
        sys.exit(0)

    limit = timeout_seconds()
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=limit, check=False)
    except subprocess.TimeoutExpired:
        report(f"ruff format 逾時（{limit:g} 秒）：{path}")
    except OSError as e:
        report(f"ruff format 無法執行：{e}")
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        report(f"ruff format 失敗（exit {result.returncode}）：{path}\n{detail}")
    sys.exit(0)


if __name__ == "__main__":
    main()
