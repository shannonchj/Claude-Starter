#!/usr/bin/env python3
"""PreToolUse hook (Bash)：攔截常見危險指令。exit 2 = 阻擋，stderr 內容會回饋給 Claude。

這是 heuristic guard，不是 sandbox：regex 無法完整解析 shell，已知繞過方式見同目錄 README.md。
輸入無法解析時 fail-closed（exit 2）；注意其他非 0 exit code 在 Claude Code 中會被當成放行。
"""

import json
import re
import subprocess
import sys

# git 執行檔：git、/usr/bin/git、"git"、'git'；前面須是開頭、空白或 ; & | ( ` 引號，
# 所以 `--git-dir /x/.git` 這種路徑裡的 .git 不算
GIT_CMD = r"""(?:^|(?<=[\s;&|(`'"]))(?:[^\s;&|()`'"]*/)?git['"]?(?![\w.-])"""
# git 全域選項的值：可含 "..." 或 '...' 引號包住的空白
GIT_VAL = r"""(?:"[^"]*"|'[^']*'|[^\s"'])+"""
# git 子命令前的全域選項：-c k=v、-C <dir>、--git-dir / --work-tree <path>、-p / -P、--opt[=v]
GIT_OPTS = (
    r"(?:\s+(?:-[cC]\s+"
    + GIT_VAL
    + r"|-[pP]|--(?:git-dir|work-tree|namespace)\s+"
    + GIT_VAL
    + r"|--[a-z][-a-z]*(?:="
    + GIT_VAL
    + r")?))*"
)
# 分支檢查用：不含會切換 repo 的 -C、--git-dir、--work-tree（見 README 已知限制）
GIT_OPTS_SAME_REPO = (
    r"(?:\s+(?:(?-i:-c)\s+"
    + GIT_VAL
    + r"|-[pP]|--namespace\s+"
    + GIT_VAL
    + r"|--(?!git-dir\b|work-tree\b)[a-z][-a-z]*(?:="
    + GIT_VAL
    + r")?))*"
)

RULES = [
    (r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f?\s+(/|~|\$HOME)(\s|$)", "禁止刪除根目錄或家目錄"),
    (
        r"\bgit\s+push\b.*\s(origin\s+)?(main|master)(\s|$)",
        "禁止直接 push 到 main/master，請推送分支並開 PR",
    ),
    (
        r"\bgit\s+push\b.*(--force\b|\s-f\b)",
        "禁止 force push；如確有需要請由使用者手動執行",
    ),
    (r"\bgit\s+reset\s+--hard\b", "禁止 git reset --hard，可能遺失未提交的變更"),
    (r"\bgit\s+clean\s+-[a-zA-Z]*f", "禁止 git clean -f，可能刪除未追蹤檔案"),
    (r"\b(DROP\s+(DATABASE|SCHEMA)|TRUNCATE\s+TABLE)\b", "禁止執行破壞性 SQL"),
    (r"\bchmod\s+(-R\s+)?777\b", "禁止 chmod 777"),
    (r"(curl|wget)[^|]*\|\s*(ba|z)?sh\b", "禁止下載後直接執行腳本"),
    (r"\bgh\s+pr\s+merge\b", "禁止由 Claude 合併 PR，請由使用者自行合併"),
    (
        GIT_CMD + GIT_OPTS + r"\s+(commit|push)\b.*\s--no-verify\b",
        "禁止 --no-verify 跳過 git hooks；請修正 hook 回報的問題",
    ),
    (
        GIT_CMD + GIT_OPTS + r"\s+commit\b(\s+--?[a-zA-Z][-a-zA-Z]*)*\s+-[a-zA-Z]*n[a-zA-Z]*(\s|$)",
        "禁止 git commit -n（等同 --no-verify）跳過 git hooks",
    ),
]


PROTECTED_BRANCHES = ("main", "master")
GIT_COMMIT = re.compile(GIT_CMD + GIT_OPTS_SAME_REPO + r"\s+commit\b", re.IGNORECASE)


def current_branch(cwd):
    """回傳 cwd 所在 repo 的分支名稱；不是 git repo、尚無 commit 或 detached HEAD 時回傳 None。"""
    try:
        r = subprocess.run(
            ["git", "--no-optional-locks", "rev-parse", "--symbolic-full-name", "HEAD"],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    ref = r.stdout.strip()
    # 用完整 ref：有同名 tag 時 --abbrev-ref 會回傳 heads/main
    if r.returncode != 0 or not ref.startswith("refs/heads/"):
        return None
    return ref.removeprefix("refs/heads/")


def commit_on_protected_branch(command, cwd):
    """在 main / master 上 commit 時回傳分支名稱。只看 hook 輸入的 cwd；沒有 cwd 時不檢查。"""
    if not isinstance(cwd, str) or not cwd or not GIT_COMMIT.search(command):
        return None
    branch = current_branch(cwd)
    return branch if branch in PROTECTED_BRANCHES else None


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


def main():
    use_utf8_stdio()
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, UnicodeDecodeError):
        fail_closed("不是 JSON")
    if not isinstance(data, dict) or not isinstance(data.get("tool_input"), dict):
        fail_closed("缺少 tool_input")
    command = data["tool_input"].get("command", "")
    if not isinstance(command, str):
        fail_closed("command 不是字串")
    for pattern, reason in RULES:
        if re.search(pattern, command, re.IGNORECASE):
            print(f"已阻擋：{reason}\n指令：{command}", file=sys.stderr)
            sys.exit(2)
    branch = commit_on_protected_branch(command, data.get("cwd"))
    if branch:
        print(
            f"已阻擋：目前在 {branch}，不可直接 commit。請先 `git switch -c feat/<主題>`"
            f"（或 fix/、chore/）再 commit\n指令：{command}",
            file=sys.stderr,
        )
        sys.exit(2)
    sys.exit(0)


if __name__ == "__main__":
    main()
