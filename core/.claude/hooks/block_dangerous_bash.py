#!/usr/bin/env python3
"""PreToolUse hook (Bash)：攔截常見危險指令。exit 2 = 阻擋，stderr 內容會回饋給 Claude。

這是 heuristic guard，不是 sandbox，已知繞過方式見同目錄 README.md。
- git commit 相關判斷（main/master 上 commit、--no-verify、commit -n）：先用 shlex 切 token 再判斷
- 其他規則：regex 比對命令字串
輸入無法解析時 fail-closed（exit 2）；注意其他非 0 exit code 在 Claude Code 中會被當成放行。
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from typing import NamedTuple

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
]

PROTECTED_BRANCHES = ("main", "master")

# ---------------------------------------------------------------- git 指令解析

SEPARATOR_CHARS = ";&|()\n`"
# heredoc 開頭：<<WORD、<<-WORD、<<'WORD'、<<"WORD"；不含 here-string <<<
HEREDOC = re.compile(r"""<<(?!<)(-?)[ \t]*(['"]?)([A-Za-z0-9_]+)\2""")
# 指向 fd 的 redirect（2>&1、>&2、>&-、0<&3）沒有作用對象，直接移除；&> / &>> 改成 > / >>。
# 否則其中的 & 會被當成指令分界，把後面的參數切到另一個指令
FD_REDIRECT = re.compile(r"\d*[<>]&(?:\d+-?|-)")
BOTH_REDIRECT = re.compile(r"&(>>?)")
# 會把字串參數當成命令執行的 shell
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
MAX_DEPTH = 5
# git 全域選項中會吃下一個 token 當值的；切換 repo 的另外標記
GIT_VALUE_OPTS = {"-c", "-C", "--git-dir", "--work-tree", "--namespace", "--config-env"}
GIT_REPO_OPTS = {"-C", "--git-dir", "--work-tree"}
# git commit 中會吃值的選項
COMMIT_SHORT_VALUE = set("mFcCt")
# 值只能直接接在字母後面（-Skeyid、-uno），不吃下一個 token
COMMIT_SHORT_ATTACHED = set("Su")
COMMIT_LONG_VALUE = {
    "--message",
    "--file",
    "--reuse-message",
    "--reedit-message",
    "--template",
    "--author",
    "--date",
    "--cleanup",
    "--fixup",
    "--squash",
    "--trailer",
    "--pathspec-from-file",
}
NO_VERIFY = "--no-verify"
NO_VERIFY_MIN_ABBREV = len("--no-ver")  # 更短會與 --no-verbose 等混淆，git 自己會報錯


class UnparsableCommand(ValueError):
    """命令無法用 shlex 切 token（例如引號未配對），或巢狀過深。"""


class GitCall(NamedTuple):
    subcommand: str | None
    args: list[str]
    switches_repo: bool


def strip_heredocs(text):
    """移除 heredoc 本文。逐字元追蹤引號，只有引號外的 << 才算 heredoc。"""
    out, pending, quote = [], [], None
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if quote == "'":
            quote = None if ch == "'" else quote
            out.append(ch)
            i += 1
        elif ch == "\\" and i + 1 < n:
            out.append(text[i : i + 2])
            i += 2
        elif quote == '"':
            quote = None if ch == '"' else quote
            out.append(ch)
            i += 1
        elif ch in "'\"":
            quote = ch
            out.append(ch)
            i += 1
        elif ch == "\n" and pending:
            out.append(ch)
            i += 1
            for word, dash in pending:  # 依序跳過每個 heredoc 的本文
                while i < n:
                    j = text.find("\n", i)
                    line, i = (text[i:], n) if j < 0 else (text[i:j], j + 1)
                    if (line.lstrip("\t") if dash else line) == word:
                        break
            pending = []
        else:
            m = HEREDOC.match(text, i) if ch == "<" and text[i - 1 : i] != "<" else None
            if m:
                pending.append((m.group(3), m.group(1) == "-"))
                out.append(m.group(0))
                i = m.end()
            else:
                out.append(ch)
                i += 1
    return "".join(out)


def split_commands(command):
    """切成單一指令的 token 串列。引號未配對時丟出 UnparsableCommand。"""
    text = strip_heredocs(command.replace("\\\n", ""))
    text = BOTH_REDIRECT.sub(r" \1", FD_REDIRECT.sub(" ", text))
    lexer = shlex.shlex(text, posix=True, punctuation_chars=SEPARATOR_CHARS)
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        tokens = list(lexer)
    except ValueError as exc:
        raise UnparsableCommand(str(exc)) from exc
    commands, current = [], []
    for token in tokens:
        if token and all(c in SEPARATOR_CHARS for c in token):
            if current:
                commands.append(current)
            current = []
        else:
            current.append(token)
    if current:
        commands.append(current)
    return commands


def basename(token):
    name = os.path.basename(token).lower()
    return name.removesuffix(".exe")


def shell_script(argv):
    """argv[0] 是 shell；有 -c（可與其他短選項合寫，如 -lc）時回傳要執行的字串。"""
    i, has_c = 1, False
    while i < len(argv):
        token = argv[i]
        if token in ("-o", "+o"):
            i += 2
        elif token[:1] in "-+" and len(token) > 1 and token != "--":
            has_c = has_c or (not token.startswith("--") and "c" in token)
            i += 1
        else:
            break
    return argv[i] if has_c and i < len(argv) else None


def parse_git(argv):
    """argv[0] 是 git；解析全域選項，回傳 GitCall。"""
    i, switches_repo = 1, False
    while i < len(argv) and argv[i].startswith("-"):
        opt = argv[i]
        name = opt.split("=", 1)[0]
        if name in GIT_REPO_OPTS:
            switches_repo = True
        i += 2 if opt in GIT_VALUE_OPTS else 1
    if i >= len(argv):
        return GitCall(None, [], switches_repo)
    return GitCall(argv[i], argv[i + 1 :], switches_repo)


def git_invocations(command, depth=0):
    """回傳命令中每個 git 呼叫。引號未配對或巢狀過深時丟出 UnparsableCommand。

    不只看指令開頭：單一指令中任何 basename 是 git 的 token 都當成 git 呼叫的起點，
    所以 sudo、timeout、xargs 等前綴不必逐一列舉（代價是 `echo git commit -n` 這種未加引號的
    文字也會被當成 git 呼叫，只會多擋）。`sh -c '...'`、`eval ...` 的字串參數遞迴解析。
    """
    if depth > MAX_DEPTH:
        raise UnparsableCommand("巢狀 shell / eval 過深")
    calls = []
    for argv in split_commands(command):
        for i, token in enumerate(argv):
            name = basename(token)
            if name == "git":
                calls.append(parse_git(argv[i:]))
            elif name in SHELLS:
                script = shell_script(argv[i:])
                if script is not None:
                    calls.extend(git_invocations(script, depth + 1))
            elif name == "eval":
                calls.extend(git_invocations(" ".join(argv[i + 1 :]), depth + 1))
    return calls


def is_no_verify(token):
    return len(token) >= NO_VERIFY_MIN_ABBREV and NO_VERIFY.startswith(token.split("=", 1)[0])


def commit_skips_hooks(args):
    """git commit 的參數含 --no-verify（可縮寫）或短選項 -n 時回傳 True；略過選項的值與 -- 之後。"""
    i = 0
    while i < len(args):
        token = args[i]
        if token == "--":
            return False
        if token.startswith("--"):
            if is_no_verify(token):
                return True
            if token in COMMIT_LONG_VALUE:
                i += 1
        elif token.startswith("-") and len(token) > 1:
            for pos, ch in enumerate(token[1:], start=1):
                if ch == "n":
                    return True
                if ch in COMMIT_SHORT_ATTACHED:
                    break  # 其餘字元是值
                if ch in COMMIT_SHORT_VALUE:
                    if pos == len(token) - 1:
                        i += 1  # 值在下一個 token
                    break  # 其餘字元是值
        i += 1
    return False


def push_skips_hooks(args):
    for token in args:
        if token == "--":
            return False
        if token.startswith("--") and is_no_verify(token):
            return True
    return False


def skips_hooks(call):
    if call.subcommand == "commit":
        return commit_skips_hooks(call.args)
    if call.subcommand == "push":
        return push_skips_hooks(call.args)
    return False


# ---------------------------------------------------------------- 分支檢查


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
    return ref[len("refs/heads/") :]


def commit_on_protected_branch(calls, cwd):
    """在 main / master 上 commit 時回傳分支名稱。只看 hook 輸入的 cwd；沒有 cwd 時不檢查。"""
    if not isinstance(cwd, str) or not cwd:
        return None
    if not any(c.subcommand == "commit" and not c.switches_repo for c in calls):
        return None
    branch = current_branch(cwd)
    return branch if branch in PROTECTED_BRANCHES else None


# ---------------------------------------------------------------- 進入點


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


def block(reason, command):
    print(f"已阻擋：{reason}\n指令：{command}", file=sys.stderr)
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
            block(reason, command)
    try:
        calls = git_invocations(command)
    except UnparsableCommand as exc:
        if re.search(r"\bgit\b", command, re.IGNORECASE):
            block(
                f"無法解析指令（{exc}），無法確認 git 指令是否安全。"
                "請確認引號成對，多行 commit 訊息改用 heredoc 或 `git commit -F <檔案>`",
                command,
            )
        calls = []
    if any(skips_hooks(c) for c in calls):
        block("禁止 --no-verify / git commit -n 跳過 git hooks；請修正 hook 回報的問題", command)
    branch = commit_on_protected_branch(calls, data.get("cwd"))
    if branch:
        block(
            f"目前在 {branch}，不可直接 commit。請先 `git switch -c feat/<主題>`"
            "（或 fix/、chore/）再 commit",
            command,
        )
    sys.exit(0)


if __name__ == "__main__":
    main()
