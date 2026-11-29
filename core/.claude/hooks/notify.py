#!/usr/bin/env python3
"""Notification hook（可選，預設不啟用）：Claude 等待確認或回覆時發出 OS 通知。

- 只顯示依 notification_type 決定的固定文字，不轉送 message / title（可能含任務內容）
- macOS 使用 osascript、Linux 使用 notify-send；其他平台或找不到工具時不做事
- 通知失敗或逾時都不影響 Claude（Notification hook 的 exit code 會被忽略），一律 exit 0
啟用方式見同目錄 README.md「可選 hooks」。
"""

import json
import os
import shutil
import subprocess
import sys

TEXT = {
    "permission_prompt": "Claude Code 需要你的確認",
    "idle_prompt": "Claude Code 等待你的回覆",
}
DEFAULT_TEXT = "Claude Code 通知"
TITLE = "Claude Code"


def notification_type():
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return data.get("notification_type") if isinstance(data, dict) else None


def command(platform: str, text: str):
    if platform == "darwin" and shutil.which("osascript"):
        return ["osascript", "-e", f'display notification "{text}" with title "{TITLE}"']
    if platform.startswith("linux") and shutil.which("notify-send"):
        return ["notify-send", TITLE, text]
    return None


def main():
    text = TEXT.get(notification_type(), DEFAULT_TEXT)
    # CLAUDE_STARTER_NOTIFY_PLATFORM 只用於測試與除錯
    platform = os.environ.get("CLAUDE_STARTER_NOTIFY_PLATFORM") or sys.platform
    cmd = command(platform, text)
    if cmd is None:
        sys.exit(0)
    try:
        timeout = float(os.environ.get("CLAUDE_STARTER_NOTIFY_TIMEOUT", "5"))
    except ValueError:
        timeout = 5.0
    try:
        subprocess.run(cmd, capture_output=True, timeout=timeout, check=False)
    except (subprocess.TimeoutExpired, OSError):
        pass
    sys.exit(0)


if __name__ == "__main__":
    main()
