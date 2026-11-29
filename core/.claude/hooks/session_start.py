#!/usr/bin/env python3
"""SessionStart hook（可選，預設不啟用）：新 session 開始時輸出最多 3 行狀態提示。

- 輸出 git branch、未提交的檔案數（不列檔名）、是否有 docs/progress.md
- 只讀取狀態、不寫入任何檔案：git 一律加 --no-optional-locks，避免刷新 .git/index
- 不讀取 progress 檔內容，只檢查是否存在
- 任何錯誤只略過該行；exit 0
啟用方式見同目錄 README.md「可選 hooks」。
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

GIT_TIMEOUT = 5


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
        lines.append(f"Git branch：{branch.strip()}")
        status = git(project, "status", "--porcelain")
        if status is not None:
            lines.append(f"未提交的檔案：{len(status.splitlines())} 個")

    if (project / "docs" / "progress.md").is_file():
        lines.append("有 docs/progress.md：長任務請先讀取（/progress 更新）")

    if lines:
        print("\n".join(lines))
    sys.exit(0)


if __name__ == "__main__":
    main()
