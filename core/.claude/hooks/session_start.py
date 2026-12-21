#!/usr/bin/env python3
"""SessionStart hook（預設註冊）：新 session 開始時輸出最多 3 行狀態提示。

- 第 1 行：git branch 與未提交的檔案數（不列檔名）
- 第 2 行：有 docs/progress.md 時提示先讀（不讀內容，只檢查是否存在）
- 第 3 行：這台電腦沒有部署全域的危險指令 guard（block_dangerous_bash.py）時警告；
  雲端 session（CLAUDE_CODE_REMOTE=true）不提示，專案 settings.local.json 已註冊 guard（--with-bash-guard）也不提示
- 只讀取狀態、不寫入任何檔案：git 一律加 --no-optional-locks，避免刷新 .git/index
- 任何錯誤只略過該行；exit 0
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

GIT_TIMEOUT = 5
GUARD = "block_dangerous_bash.py"
PROJECT_DIR_VAR = "$CLAUDE_PROJECT_DIR"
# 使用者層的 hook 指令：<claude_home>/hooks/<script>（與 claude_starter/cli.py 的 USER_HOOK_SCRIPT 相同）
USER_HOOK_SCRIPT = re.compile(r"[/\\]hooks[/\\]([\w.-]+\.py)")
GUARD_WARNING = (
    "警告：這台電腦沒有部署全域的危險指令 guard（block_dangerous_bash.py），"
    "目前只有專案 permission deny 補底；請在 claude-starter repo 執行 scripts/install_user.py install"
)


def use_utf8_stdout():
    """PYTHONIOENCODING 會蓋過 -X utf8；stdout 不是 UTF-8 時印中文會 crash。"""
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass


def git(project: Path, *args):
    if shutil.which("git") is None:
        return None
    try:
        result = subprocess.run(
            ["git", "--no-optional-locks", *args],
            cwd=project,
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None
    return result.stdout if result.returncode == 0 else None


def load_settings(path: Path):
    """讀取 settings JSON；不存在、無法解析或不是 object 時回傳 {}。只用於 settings 檔。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def hook_commands(settings: dict):
    hooks = settings.get("hooks")
    if not isinstance(hooks, dict):
        return
    for entries in hooks.values():
        for entry in entries if isinstance(entries, list) else []:
            items = entry.get("hooks") if isinstance(entry, dict) else None
            for item in items if isinstance(items, list) else []:
                command = item.get("command") if isinstance(item, dict) else None
                if isinstance(command, str):
                    yield command


def claude_home() -> Path:
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(env).expanduser() if env else Path.home() / ".claude"


def guard_available(project: Path) -> bool:
    """全域 settings 以絕對路徑註冊 guard，或專案 settings.local.json 註冊了 guard。"""
    for command in hook_commands(load_settings(claude_home() / "settings.json")):
        if PROJECT_DIR_VAR not in command and GUARD in USER_HOOK_SCRIPT.findall(command):
            return True
    local = load_settings(project / ".claude" / "settings.local.json")
    return any(GUARD in command for command in hook_commands(local))


def main():
    use_utf8_stdout()
    try:
        json.load(sys.stdin)
    except (json.JSONDecodeError, UnicodeDecodeError):
        pass
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or ".")
    lines = []

    branch = git(project, "rev-parse", "--abbrev-ref", "HEAD")
    if branch is not None:
        line = f"Git branch：{branch.strip()}"
        status = git(project, "status", "--porcelain")
        if status is not None:
            line += f"（未提交的檔案：{len(status.splitlines())} 個）"
        lines.append(line)

    if (project / "docs" / "progress.md").is_file():
        lines.append("有 docs/progress.md：長任務請先讀取（/progress 更新）")

    if os.environ.get("CLAUDE_CODE_REMOTE") != "true":
        try:
            missing = not guard_available(project)
        except (OSError, RuntimeError):  # 例如找不到 home 目錄：無法判斷就不提示
            missing = False
        if missing:
            lines.append(GUARD_WARNING)

    if lines:
        print("\n".join(lines))
    sys.exit(0)


if __name__ == "__main__":
    main()
