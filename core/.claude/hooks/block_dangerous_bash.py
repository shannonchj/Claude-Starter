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
# 參數字串的處理方式是「列舉安全的一方」：只有這些指令的參數確定不會被當成命令執行，
# 其他指令（sh -c、ssh、su -c、python -c、不認得的工具……）的參數字串含 git 就遞迴解析。
# 漏列的後果是多擋，不是漏擋
DATA_COMMANDS = {"echo", "printf", "grep", "egrep", "fgrep", "rg", "cat", "head", "tail"}
DATA_COMMANDS |= {"less", "wc", "jq", "gh", "git"}
# 出現這些時，管線或參數可能被當成命令執行，DATA_COMMANDS 的例外取消
# 不含 `.`：它常是路徑參數，而 `. script` 執行的是檔案，不是字串
INTERPRETERS = {"sh", "bash", "zsh", "dash", "ksh", "eval", "xargs", "source"}
GIT_WORD = re.compile(r"\bgit\b", re.IGNORECASE)
SUBSTITUTION = re.compile(r"\$\(|`")
COMMAND_CHARS = re.compile(r"[\s;&|()]")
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
    config: tuple = ()  # -c / --config-env 的 key=value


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


def parse_git(argv):
    """argv[0] 是 git；解析全域選項，回傳 GitCall。-c 定義的非 shell alias 會展開。"""
    i, switches_repo, config = 1, False, []
    while i < len(argv) and argv[i].startswith("-"):
        opt = argv[i]
        name = opt.split("=", 1)[0]
        if name in GIT_REPO_OPTS:
            switches_repo = True
        if opt in ("-c", "--config-env") and i + 1 < len(argv):
            config.append(argv[i + 1])
        elif name == "--config-env" and "=" in opt:
            config.append(opt.split("=", 1)[1])
        i += 2 if opt in GIT_VALUE_OPTS else 1
    if i >= len(argv):
        return GitCall(None, [], switches_repo, tuple(config))
    subcommand, args = argv[i], argv[i + 1 :]
    alias = config_aliases(config).get(subcommand.lower())
    if alias is not None and not alias.startswith("!"):
        try:
            expanded = shlex.split(alias)
        except ValueError as exc:
            raise UnparsableCommand(str(exc)) from exc
        if expanded:
            subcommand, args = expanded[0], expanded[1:] + args
    return GitCall(subcommand, args, switches_repo, tuple(config))


def config_aliases(config):
    """-c alias.<name>=<value> → {name: value}。"""
    aliases = {}
    for item in config:
        key, sep, value = item.partition("=")
        if sep and key.lower().startswith("alias."):
            aliases[key[len("alias.") :].lower()] = value
    return aliases


def should_recurse(token, data_command):
    """參數字串可能被當成命令執行時回傳 True（只看含 git 字樣的）。"""
    if not GIT_WORD.search(token):
        return False
    if SUBSTITUTION.search(token):
        return True  # $(...) 與反引號在雙引號內也會執行
    return not data_command and COMMAND_CHARS.search(token) is not None


def git_invocations(command, depth=0):
    """回傳命令中每個 git 呼叫。引號未配對或巢狀過深時丟出 UnparsableCommand。

    - 單一指令中任何位置 basename 是 git 的 token 都當成 git 呼叫的起點，前綴不必列舉
      （未加引號的 `echo git commit -n` 也算，只會多擋）
    - 參數字串含 git 時，除非指令在 DATA_COMMANDS 且命令中沒有 interpreter，否則遞迴解析；
      含 $(...)、反引號的一律遞迴解析
    - `-c alias.x='!...'` 的 shell alias 遞迴解析
    """
    if depth > MAX_DEPTH:
        raise UnparsableCommand("巢狀字串過深")
    commands = split_commands(command)
    has_interpreter = any(basename(t) in INTERPRETERS for argv in commands for t in argv)
    calls = []
    for argv in commands:
        data_command = basename(argv[0]) in DATA_COMMANDS and not has_interpreter
        for i, token in enumerate(argv):
            if basename(token) == "git":
                call = parse_git(argv[i:])
                calls.append(call)
                for alias in config_aliases(call.config).values():
                    if alias.startswith("!"):
                        calls.extend(git_invocations(alias[1:], depth + 1))
            # 包含第一個 token：`(` 等分界之後，被引號包住的字串也可能是新指令的開頭
            if should_recurse(token, data_command):
                calls.extend(git_invocations(token, depth + 1))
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


def overrides_hooks_path(call):
    return any(c.partition("=")[0].lower() == "core.hookspath" for c in call.config)


def skips_hooks(call):
    if call.subcommand in ("commit", "push") and overrides_hooks_path(call):
        return True  # -c core.hooksPath=... 等同 --no-verify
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
