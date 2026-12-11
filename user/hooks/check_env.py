#!/usr/bin/env python3
"""全域 SessionStart hook：專案的安全 hook 需要 sh 時，檢查 sh 是否存在。

claude-starter 產生的專案用 `sh .../run_hook.sh guard ...` 啟動安全 hook。找不到 sh 時指令 exit 127，
Claude Code 對 PreToolUse 視為放行，安全 hook 會靜默失效。這支 hook 只在找不到 sh 時輸出一行警告
（SessionStart 的 stdout 會加進對話），其他情況不輸出。永遠 exit 0，不影響 session 啟動。
"""

import json
import os
import shutil
import sys
from pathlib import Path


def project_dir():
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env:
        return Path(env)
    try:
        data = json.load(sys.stdin)
        if isinstance(data, dict) and isinstance(data.get("cwd"), str):
            return Path(data["cwd"])
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        pass
    return Path.cwd()


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    launcher = project_dir() / ".claude" / "hooks" / "run_hook.sh"
    if launcher.is_file() and shutil.which("sh") is None:
        print(
            "警告：這個專案的安全 hook 需要 sh（Windows 請安裝 Git for Windows 並把 Git\\usr\\bin 加入 PATH），"
            "目前找不到 sh，block_dangerous_bash / protect_files 不會生效。請提醒使用者先處理再繼續。"
        )
    return 0


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 檢查失敗不應阻擋 session
        print(f"check_env.py 執行錯誤：{exc!r}", file=sys.stderr)
    sys.exit(0)
