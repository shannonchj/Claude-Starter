#!/usr/bin/env python3
"""PreToolUse hook (Bash/Read/Edit/MultiEdit/Write/NotebookEdit/Grep)：保護機密檔案與 lockfile。exit 2 = 阻擋。

- 檔名比對不分大小寫（macOS / Windows 檔案系統預設不分大小寫）
- 檔案工具檢查 tool_input 的 file_path、notebook_path、path；Grep 的 glob 另外判斷是否瞄準機密檔名
  （`.env*`、`*.pem` 擋，`*`、`**/*.py` 不擋）。Glob 工具只列檔名、不讀內容，不攔
- Bash：把指令字串切成 token，任何 token 命中機密路徑就阻擋（與全域層相同的切詞規則）
- 輸入無法解析時 fail-closed（exit 2）；其他非 0 exit code 在 Claude Code 中會被當成放行
- 這是 heuristic guard：變數展開、編碼過的路徑、script 自行開檔都可能繞過，見 README.md
- 給沒有安裝全域層（user/hooks/guard_secrets.py）的成員當後備；共用模式與判斷由
  tests/test_guard_consistency.py 檢查兩邊一致
"""

import fnmatch
import json
import re
import sys
from pathlib import PurePosixPath

# ---- 與全域 user/hooks/guard_secrets.py 共用的模式（修改時兩邊一起改，tests/test_guard_consistency.py 檢查）----
SECRET_NAMES = {
    ".env",
    ".envrc",
    ".netrc",
    "_netrc",
    ".npmrc",
    ".pypirc",
    ".git-credentials",
    "id_rsa",
    "id_ed25519",
    "id_ecdsa",
    "id_dsa",
    "credentials.json",
}
SECRET_PREFIXES = {".env."}
SECRET_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".env", ".tfvars"}
SECRET_DIRS = {"secrets", ".ssh", ".aws"}
SECRET_DIR_PAIRS = {(".config", "gh"), (".kube", "config"), (".docker", "config.json")}
ALLOWED_NAMES = {".env.example", ".env.sample", ".env.template"}
# 判斷 glob 是否瞄準機密檔時，「一般檔案」的範例；glob 也符合這些名稱時視為一般搜尋
ORDINARY_NAMES = ("main.py", "README.md", "index.ts", "src")
# 指令字串的切分字元：空白、引號、shell 運算子、括號、逗號、等號
TOKEN_SPLIT = re.compile(r"""[\s'"`;|&<>(){}\[\],=]+""")
# ---- 共用模式結束 ----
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
FILE_KEYS = ("file_path", "notebook_path", "path", "glob")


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


def _parts(path: str):
    return [p.lower() for p in PurePosixPath(path.replace("\\", "/")).parts]


def is_secret(path: str, require_dir_separator=False) -> bool:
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
    if any(part in SECRET_DIRS for part in parts):
        return True
    return any(
        pair == tuple(parts[i : i + 2]) for i in range(len(parts)) for pair in SECRET_DIR_PAIRS
    )


def _expand_braces(pattern: str, limit=64):
    """展開 glob 的 `{a,b}`（ripgrep 支援，fnmatch 不支援）；括號不成對或展開過多時回傳 None。"""
    start = pattern.find("{")
    if start == -1:
        return None if "}" in pattern else [pattern]
    depth = 0
    for end in range(start, len(pattern)):
        if pattern[end] == "{":
            depth += 1
        elif pattern[end] == "}":
            depth -= 1
            if depth == 0:
                break
    else:
        return None
    options, depth, current = [], 0, ""
    for char in pattern[start + 1 : end]:
        if char == "," and depth == 0:
            options.append(current)
            current = ""
            continue
        depth += {"{": 1, "}": -1}.get(char, 0)
        current += char
    options.append(current)
    results = []
    for option in options:
        expanded = _expand_braces(pattern[:start] + option + pattern[end + 1 :], limit)
        if expanded is None:
            return None
        results.extend(expanded)
        if len(results) > limit:
            return None
    return results


def glob_targets_secret(pattern: str) -> bool:
    """glob 的最後一段是否瞄準機密檔名：符合任一機密範例、且不符合任何一般範例。

    `.env*`、`*.pem` 會擋；`*`、`*.*`、`**/*.py` 不擋。`{a,b}` 先展開；無法解析時視為機密。
    """
    alternatives = _expand_braces(pattern)
    if alternatives is None:
        return True
    samples = (
        sorted(SECRET_NAMES)
        + [f"{p}x" for p in sorted(SECRET_PREFIXES)]
        + [f"x{s}" for s in sorted(SECRET_SUFFIXES)]
    )
    ordinary = [n.lower() for n in ORDINARY_NAMES]
    for alternative in alternatives:
        parts = _parts(alternative)
        if not parts:
            continue
        name = parts[-1]
        if any(fnmatch.fnmatchcase(s, name) for s in samples) and not any(
            fnmatch.fnmatchcase(o, name) for o in ordinary
        ):
            return True
    return False


def secret_in_command(command: str):
    for token in TOKEN_SPLIT.split(command):
        token = token.strip()
        # 去掉 PowerShell 的 -Path: 這類前綴與結尾標點
        token = token.split(":", 1)[1] if re.match(r"^-\w+:", token) else token
        token = token.rstrip(".")
        if len(token) > 1 and is_secret(token, require_dir_separator=True):
            return token
    return None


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

    if tool == "Bash":
        command = tool_input.get("command", "")
        if not isinstance(command, str):
            fail_closed("command 不是字串")
        hit = secret_in_command(command)
        if hit:
            print(
                f"已阻擋：指令中出現機密路徑 {hit}，不可透過 shell 讀取或複製機密檔。"
                "需要設定值請詢問使用者或參考 .env.example；"
                "要修改 .gitignore 等檔案請用 Edit 工具",
                file=sys.stderr,
            )
            sys.exit(2)
        sys.exit(0)

    for key in FILE_KEYS:
        value = tool_input.get(key)
        if value is None or value == "":
            continue
        if not isinstance(value, str):
            fail_closed(f"{key} 不是字串")
        if is_secret(value) or (key == "glob" and glob_targets_secret(value)):
            print(
                f"已阻擋：{value} 為機密檔案，不可讀取或修改。需要設定值請詢問使用者或參考 .env.example",
                file=sys.stderr,
            )
            sys.exit(2)

    path = tool_input.get("file_path") or tool_input.get("path") or ""
    if not path:
        sys.exit(0)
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
