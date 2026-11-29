#!/usr/bin/env python3
"""PreToolUse hook (Read/Edit/MultiEdit/Write/Grep)：保護機密檔案與 lockfile。exit 2 = 阻擋。

- 檔名比對不分大小寫（macOS / Windows 檔案系統預設不分大小寫）
- Read/Edit/Write 檢查 tool_input.file_path；Grep 檢查 tool_input.path
- 輸入無法解析時 fail-closed（exit 2）；其他非 0 exit code 在 Claude Code 中會被當成放行
- 這是 heuristic guard：只看工具參數中的路徑，不涵蓋 Bash 或 script 自行開檔，見 README.md
"""

import json
import sys
from pathlib import PurePosixPath

SECRET_NAMES = {".env", "id_rsa", "id_ed25519", "credentials.json"}
SECRET_SUFFIXES = {".pem", ".key", ".p12", ".pfx"}
SECRET_DIRS = {"secrets"}
ALLOWED_NAMES = {".env.example"}
LOCKFILES = {
    "uv.lock",
    "poetry.lock",
    "Pipfile.lock",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "Cargo.lock",
    "go.sum",
    "composer.lock",
    "Gemfile.lock",
}
WRITE_TOOLS = {"Edit", "MultiEdit", "Write"}


def use_utf8_stdio():
    """PYTHONIOENCODING 會蓋過 -X utf8；確保阻擋原因以可讀的 UTF-8 回饋給 Claude。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def fail_closed(detail):
    print(
        f"已阻擋：無法解析 hook 輸入（{detail}）。若 Claude Code 更新了 hook 格式，"
        "請更新 claude-starter，或暫時用 /hooks 停用此 hook",
        file=sys.stderr,
    )
    sys.exit(2)


def is_secret(path: str) -> bool:
    p = PurePosixPath(path.replace("\\", "/"))
    name = p.name.lower()
    if name in ALLOWED_NAMES:
        return False
    return (
        name in SECRET_NAMES
        or name.startswith(".env.")
        or p.suffix.lower() in SECRET_SUFFIXES
        or any(part.lower() in SECRET_DIRS for part in p.parts)
    )


def main():
    use_utf8_stdio()
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, UnicodeDecodeError):
        fail_closed("不是 JSON")
    if not isinstance(data, dict) or not isinstance(data.get("tool_input"), dict):
        fail_closed("缺少 tool_input")
    tool = data.get("tool_name", "")
    tool_input = data["tool_input"]
    path = tool_input.get("file_path") or tool_input.get("path") or ""
    if not isinstance(path, str):
        fail_closed("路徑不是字串")
    if not path:
        sys.exit(0)

    if is_secret(path):
        print(
            f"已阻擋：{path} 為機密檔案，不可讀取或修改。需要設定值請詢問使用者或參考 .env.example",
            file=sys.stderr,
        )
        sys.exit(2)

    name = PurePosixPath(path.replace("\\", "/")).name
    if tool in WRITE_TOOLS and name in LOCKFILES:
        print(
            f"已阻擋：不可手動編輯 lockfile {name}，請使用套件管理工具更新依賴（且需先詢問使用者）",
            file=sys.stderr,
        )
        sys.exit(2)

    sys.exit(0)


if __name__ == "__main__":
    main()
