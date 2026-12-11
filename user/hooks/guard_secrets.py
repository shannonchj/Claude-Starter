#!/usr/bin/env python3
"""全域 PreToolUse hook：阻擋讀寫機密檔。exit 2 = 阻擋，stderr 回饋給 Claude。

由 `scripts/install_user.py` 安裝到 ~/.claude/hooks/，用絕對路徑的 Python 直接執行（不經過 sh），
所以 Windows 原生環境也能運作。只用標準庫。

- 檔案工具（Read/Edit/MultiEdit/Write/NotebookEdit/Grep/Glob）：比對 file_path、path、pattern、glob
  （Grep 的 pattern 是搜尋文字，不是路徑，不比對）
- Bash / PowerShell：把指令字串切成 token，任何 token 命中機密路徑就阻擋，不分讀取方式
  （cat、type、Get-Content、head、tail、less、more、copy、cp、python -c、node -e…）
- 例外：.env.example、.env.sample、.env.template
- `--deny-dir NAME`（可重複）：額外把名為 NAME 的資料夾視為機密，給個別資料夾的 settings 使用
- 輸入無法解析或 hook 自身出錯時 fail-closed（exit 2）

這是 heuristic guard：變數展開、編碼過的路徑、script 自行開檔都可能繞過；permissions.deny 是另一層。
規則必須與 core/.claude/hooks/protect_files.py 一致（tests/test_guard_consistency.py 檢查）。
"""

import json
import re
import sys
from pathlib import PurePosixPath

# ---- 與 protect_files.py 共用的模式（修改時兩邊一起改）----
SECRET_NAMES = {".env", "id_rsa", "id_ed25519", "credentials.json"}
SECRET_PREFIXES = {".env."}
SECRET_SUFFIXES = {".pem", ".key", ".p12", ".pfx"}
SECRET_DIRS = {"secrets", ".ssh", ".aws"}
SECRET_DIR_PAIRS = {(".config", "gh")}
ALLOWED_NAMES = {".env.example", ".env.sample", ".env.template"}
# ---- 共用模式結束 ----

FILE_KEYS = ("file_path", "notebook_path", "path", "pattern", "glob")
SHELL_TOOLS = {"Bash", "PowerShell"}
# 指令字串的切分字元：空白、引號、shell 運算子、括號、逗號、等號
TOKEN_SPLIT = re.compile(r"""[\s'"`;|&<>(){}\[\],=]+""")


def use_utf8_stdio():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def block(message):
    print(f"已阻擋：{message}", file=sys.stderr)
    sys.exit(2)


def _parts(path: str):
    return [p.lower() for p in PurePosixPath(path.replace("\\", "/")).parts]


def is_secret(path: str, extra_dirs=frozenset(), require_dir_separator=False) -> bool:
    """path 是否命中機密模式；比對不分大小寫，反斜線視為路徑分隔。

    require_dir_separator：Bash token 用。只有含路徑分隔的 token 才做資料夾比對，
    避免 commit 訊息裡的單字（例如 secrets）被誤擋。
    """
    parts = _parts(path)
    if not parts:
        return False
    name = parts[-1]
    if name in ALLOWED_NAMES:
        return False
    if (
        name in SECRET_NAMES
        or any(name.startswith(p) for p in SECRET_PREFIXES)
        or PurePosixPath(name).suffix in SECRET_SUFFIXES
    ):
        return True
    if require_dir_separator and "/" not in path.replace("\\", "/"):
        return False
    dirs = SECRET_DIRS | {d.lower() for d in extra_dirs}
    if any(part in dirs for part in parts):
        return True
    return any(
        pair == tuple(parts[i : i + 2]) for i in range(len(parts)) for pair in SECRET_DIR_PAIRS
    )


def secret_in_command(command: str, extra_dirs=frozenset()):
    for token in TOKEN_SPLIT.split(command):
        token = token.strip()
        # 去掉 PowerShell 的 -Path: 這類前綴與結尾標點
        token = token.split(":", 1)[1] if re.match(r"^-\w+:", token) else token
        token = token.rstrip(".")
        if len(token) > 1 and is_secret(token, extra_dirs, require_dir_separator=True):
            return token
    return None


def parse_args(argv):
    extra = set()
    it = iter(argv)
    for arg in it:
        if arg == "--deny-dir":
            value = next(it, "")
            if not value:
                block("guard_secrets.py 的 --deny-dir 缺少資料夾名稱")
            extra.add(value)
        else:
            block(f"guard_secrets.py 不認得的參數：{arg}")
    return frozenset(extra)


def check(data, extra_dirs):
    if not isinstance(data, dict) or not isinstance(data.get("tool_input"), dict):
        block(
            "無法解析 hook 輸入（缺少 tool_input）。請更新 guard_secrets.py，或用 /hooks 暫時停用"
        )
    tool = data.get("tool_name", "")
    tool_input = data["tool_input"]

    if tool in SHELL_TOOLS:
        command = tool_input.get("command", "")
        if not isinstance(command, str):
            block("command 不是字串")
        hit = secret_in_command(command, extra_dirs)
        if hit:
            block(
                f"指令中出現機密路徑 {hit}，不可透過 shell 讀取或複製機密檔。"
                "需要設定值請詢問使用者或參考 .env.example；"
                "要修改 .gitignore 等檔案請用 Edit 工具"
            )
        return

    for key in FILE_KEYS:
        if tool == "Grep" and key == "pattern":
            continue
        value = tool_input.get(key)
        if isinstance(value, str) and value and is_secret(value, extra_dirs):
            block(
                f"{value} 為機密檔案或資料夾，不可讀取或修改。需要設定值請詢問使用者或參考 .env.example"
            )


def main(argv=None):
    use_utf8_stdio()
    extra_dirs = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, UnicodeDecodeError):
        block("無法解析 hook 輸入（不是 JSON）。請更新 guard_secrets.py，或用 /hooks 暫時停用")
    check(data, extra_dirs)
    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except BaseException as exc:  # noqa: BLE001 fail-closed：hook 自身出錯一律阻擋
        print(f"已阻擋：guard_secrets.py 執行錯誤（{exc!r}）", file=sys.stderr)
        sys.exit(2)
