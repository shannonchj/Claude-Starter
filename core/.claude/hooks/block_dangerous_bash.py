#!/usr/bin/env python3
"""PreToolUse hook (Bash)：攔截常見危險指令。exit 2 = 阻擋，stderr 內容會回饋給 Claude。

這是 heuristic guard，不是 sandbox，已知繞過方式見同目錄 README.md。
- git commit / push、丟棄變更（checkout / restore 整個目錄、stash clear）、rm、gh api 合併 PR：
  先用 shlex 切 token（參數字串遞迴解析）再判斷
- 其他規則（reset --hard、clean -f、chmod 777、curl | sh、gh pr merge、破壞性 SQL）：regex 比對命令字串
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

MERGE_PR_REASON = "禁止由 Claude 合併 PR，請由使用者自行合併"
RULES = [
    (r"\bgit\s+reset\s+--hard\b", "禁止 git reset --hard，可能遺失未提交的變更"),
    (r"\bgit\s+clean\s+-[a-zA-Z]*f", "禁止 git clean -f，可能刪除未追蹤檔案"),
    (r"\b(DROP\s+(DATABASE|SCHEMA|TABLE)|TRUNCATE\s+TABLE)\b", "禁止執行破壞性 SQL"),
    (r"\bchmod\s+(-R\s+)?777\b", "禁止 chmod 777"),
    (r"(curl|wget)[^|]*\|\s*(ba|z)?sh\b", "禁止下載後直接執行腳本"),
    (r"\bgh\s+pr\s+merge\b", MERGE_PR_REASON),
]

PROTECTED_BRANCHES = ("main", "master")

# ---------------------------------------------------------------- git 指令解析

SEPARATOR_CHARS = ";&|()\n`"
# 指向 fd 的 redirect（2>&1、>&2、>&-、0<&3）沒有作用對象，直接移除；&> / &>> 改成 > / >>。
# 否則其中的 & 會被當成指令分界，把後面的參數切到另一個指令
FD_REDIRECT = re.compile(r"\d*[<>]&(?:\d+-?|-)")
BOTH_REDIRECT = re.compile(r"&(>>?)")
# 原則：放行方向的判斷不依賴「某個程式會不會執行字串」的模型（模型錯就是繞過）。
# 任何指令的參數字串，只要去掉引號與反斜線後含 git 字樣、且可能構成命令，就遞迴解析；
# 唯一的放行條件是字串裡沒有 git（變數組出來的屬於範圍外，見 README）
GIT_WORD = re.compile(r"\bgit\b", re.IGNORECASE)
QUOTING = re.compile(r"""[\\'"]""")
COMMAND_CHARS = re.compile(r"[\s;&|()`]")
MAX_DEPTH = 5
# commit / push 帶有 -c 設定或 GIT_* 環境變數時，只放行確定與 hooks 無關的項目（列舉安全的一方）
SAFE_CONFIG_PREFIXES = ("user.", "color.", "advice.", "i18n.")
SAFE_CONFIG_KEYS = {"commit.gpgsign", "core.editor", "core.pager", "core.quotepath"}
SAFE_GIT_ENV = {
    "GIT_EDITOR",
    "GIT_SEQUENCE_EDITOR",
    "GIT_PAGER",
    "GIT_TERMINAL_PROMPT",
    "GIT_AUTHOR_NAME",
    "GIT_AUTHOR_EMAIL",
    "GIT_AUTHOR_DATE",
    "GIT_COMMITTER_NAME",
    "GIT_COMMITTER_EMAIL",
    "GIT_COMMITTER_DATE",
}
GIT_ENV_ASSIGNMENT = re.compile(r"^(GIT_[A-Za-z0-9_]*)=")
HOOK_SUBCOMMANDS = ("commit", "push")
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
    config: tuple = ()  # -c / --config-env 的 key=value，以及 env:GIT_*=value


def split_commands(command):
    """切成單一指令的 token 串列。引號未配對時丟出 UnparsableCommand。"""
    # heredoc 本文不移除：<<EOF 的本文會展開 $(...)，<<'EOF' 的本文也可能被 bash 等接收端執行
    text = command.replace("\\\n", "")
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


FALLBACK_SPLIT = re.compile(r"[\s;&|()`<>]+")


def fallback_commands(command):
    """shlex 無法解析時（例如 heredoc 本文的 don't）的備援切詞：去掉所有引號與反斜線，
    以空白與分界字元切詞，整段當成一個指令。只會比 shlex 看到更多 git 呼叫，不會更少。"""
    tokens = [t for t in FALLBACK_SPLIT.split(QUOTING.sub("", command)) if t]
    return [tokens] if tokens else []


REDIRECT_PREFIX = re.compile(r"^[0-9]*[<>&]+")


def basename(token):
    """token 的檔名（小寫、去掉 .exe）。先去掉開頭的重導向符號：shlex 會把 <<<git 黏成同一個 token。"""
    name = os.path.basename(REDIRECT_PREFIX.sub("", token)).lower()
    return name.removesuffix(".exe")


def parse_git(argv, env=()):
    """argv[0] 是 git；回傳 GitCall 串列。

    第一個非選項 token 是主要子命令。不推測哪些全域選項會吃值（例如新版的 --attr-source）：
    之後任何位置的 commit / push 也各自當成一個可能的呼叫（多擋）。
    """
    i, switches_repo, config = 1, False, list(env)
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
    config = tuple(config)
    if i >= len(argv):
        return [GitCall(None, [], switches_repo, config)]
    calls = [GitCall(argv[i], argv[i + 1 :], switches_repo, config)]
    for j in range(i + 1, len(argv)):
        if argv[j] in HOOK_SUBCOMMANDS:
            calls.append(GitCall(argv[j], argv[j + 1 :], switches_repo, config))
    return calls


def config_key(item):
    return item.partition("=")[0].lower()


def defines_alias(call):
    """命令中以 -c / --config-env 定義 alias：無法確定實際執行的子命令，不模擬 git 的 alias 解析。"""
    return any(config_key(c).startswith("alias.") for c in call.config)


def may_commit(call):
    return call.subcommand == "commit" or defines_alias(call)


def is_safe_config(item):
    key = config_key(item)
    return key in SAFE_CONFIG_KEYS or key.startswith(SAFE_CONFIG_PREFIXES)


def unverifiable_config(call):
    """commit / push 帶有無法確認與 hooks 無關的 -c 設定或 GIT_* 環境變數時回傳 True。"""
    return call.subcommand in HOOK_SUBCOMMANDS and not all(is_safe_config(c) for c in call.config)


def should_recurse(token, watch_re=GIT_WORD):
    """參數字串去掉引號與反斜線後符合 watch_re、且含空白或 shell 分界字元時，當成可能被執行的命令。"""
    return watch_re.search(QUOTING.sub("", token)) is not None and bool(COMMAND_CHARS.search(token))


class ArgvLevel(NamedTuple):
    """一層命令字串的解析結果：commands 是各指令的 argv；nested 以 (指令索引, token 索引) 對應遞迴解析的參數字串。"""

    commands: list
    nested: dict


def argv_tree(command, watch_re, depth=0):
    """切指令，並遞迴解析符合 should_recurse 的參數字串。巢狀過深時丟出 UnparsableCommand；
    shlex 無法解析時改用備援切詞。"""
    if depth > MAX_DEPTH:
        raise UnparsableCommand("巢狀字串過深")
    try:
        commands = split_commands(command)
    except UnparsableCommand:
        commands = fallback_commands(command)
    nested = {
        (ci, ti): argv_tree(token, watch_re, depth + 1)
        for ci, argv in enumerate(commands)
        for ti, token in enumerate(argv)
        if should_recurse(token, watch_re)
    }
    return ArgvLevel(commands, nested)


def walk_argvs(command, watch_re, depth=0):
    """回傳命令與其巢狀參數字串中的所有 argv（list of list）。例外同 argv_tree。"""
    out = []

    def visit(level):
        for ci, argv in enumerate(level.commands):
            out.append(argv)
            for ti in range(len(argv)):
                if (ci, ti) in level.nested:
                    visit(level.nested[(ci, ti)])

    visit(argv_tree(command, watch_re, depth))
    return out


def _level_git_calls(level, env):
    env = tuple(env) + tuple(
        "env:" + token
        for argv in level.commands
        for token in argv
        if (m := GIT_ENV_ASSIGNMENT.match(token)) and m.group(1) not in SAFE_GIT_ENV
    )
    calls = []
    for ci, argv in enumerate(level.commands):
        for ti, token in enumerate(argv):
            if basename(token) == "git":
                calls.extend(parse_git(argv[ti:], env))
            if (ci, ti) in level.nested:
                calls.extend(_level_git_calls(level.nested[(ci, ti)], env))
    return calls


def git_invocations(command, depth=0, env=()):
    """回傳命令中每個 git 呼叫。巢狀過深時丟出 UnparsableCommand；shlex 無法解析時改用備援切詞。

    - 單一指令中任何位置 basename 是 git 的 token 都當成 git 呼叫的起點，前綴不必列舉
    - 任何指令的參數字串（should_recurse 為真者）一律遞迴解析，沒有例外清單
    - 命令中任何位置的 GIT_*=... 賦值（不在 SAFE_GIT_ENV）都附加到這一層與巢狀的每個 git 呼叫
    """
    return _level_git_calls(argv_tree(command, GIT_WORD, depth), env)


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
    return any(config_key(c) == "core.hookspath" for c in call.config)


def skips_hooks(call):
    if call.subcommand in ("commit", "push") and overrides_hooks_path(call):
        return True  # -c core.hooksPath=... 等同 --no-verify
    if call.subcommand == "commit":
        return commit_skips_hooks(call.args)
    if call.subcommand == "push":
        return push_skips_hooks(call.args)
    return False


# ---------------------------------------------------------------- push、丟棄變更、rm、gh

# rm 與 gh 用 walk_argvs 取得 argv；參數字串含這些字樣時遞迴解析
WATCH = re.compile(r"\b(git|rm|gh)\b", re.IGNORECASE)

PUSH_REASON = "禁止直接 push 到 main/master，請推送分支並開 PR"
FORCE_REASON = "禁止 force push；如確有需要請由使用者手動執行"
PUSH_ALL_REASON = "禁止 git push --all / --mirror、matching refspec（: 或 +:）與含 * 的 refspec：會一併推送 main/master"
PUSH_SWITCHED_REASON = (
    "git -C / --git-dir / --work-tree 的 push 沒有寫出目的分支，無法確認是否推送到 main/master；"
    "請明確寫出 `git push origin <分支>`"
)
DISCARD_REASON = (
    "禁止丟棄整個目錄的未提交變更（git checkout / restore 整個目錄、git stash clear）；"
    "請指定檔案，或由使用者手動執行"
)
RM_REASON = "禁止刪除根目錄、家目錄或整個目前目錄（rm 的目標是 /、~、$HOME、.、..、* 等）"

PUSH_VALUE_OPTS = {"--repo", "-o", "--push-option", "--receive-pack", "--exec"}
# git 接受長選項的唯一縮寫：名稱是這些選項的前綴、且至少到 --for 時都當成 force（列舉危險的一方）
FORCE_LONG = ("--force", "--force-with-lease", "--force-if-includes")
FORCE_MIN_ABBREV = len("--for")
PUSH_ALL_LONG = ("--all", "--mirror")
PUSH_ALL_MIN_ABBREV = len("--al")
CURRENT_BRANCH_REFS = {"head", "@"}
# 代表整個目錄（或整個 repo）的 pathspec
WHOLE_TREE_PATHS = {".", "./", "..", "../", ":/", "*", "./*"}
RM_DANGEROUS_TARGETS = {
    "/",
    "/*",
    "~",
    "~/*",
    "$home",
    "${home}",
    "$home/*",
    "${home}/*",
    ".",
    "./*",
    "*",
    "..",
    "../*",
}
NO_PRESERVE_ROOT = "--no-preserve-root"
NO_PRESERVE_ROOT_MIN_ABBREV = len("--n")
MERGE_API = re.compile(r"/pulls/\d+/merge\b", re.IGNORECASE)


def _abbrev_of(token, names, min_len):
    name = token.split("=", 1)[0]
    return len(name) >= min_len and any(full.startswith(name) for full in names)


def parse_push(args):
    """回傳 (force, push_all, positional)；positional[0] 是 remote，其餘是 refspec。"""
    force = push_all = False
    positional, i = [], 0
    while i < len(args):
        token = args[i]
        if token == "--":
            positional.extend(args[i + 1 :])
            break
        if token.startswith("--"):
            force = force or _abbrev_of(token, FORCE_LONG, FORCE_MIN_ABBREV)
            push_all = push_all or _abbrev_of(token, PUSH_ALL_LONG, PUSH_ALL_MIN_ABBREV)
            if token in PUSH_VALUE_OPTS:
                i += 1
        elif token.startswith("-") and len(token) > 1:
            for pos, ch in enumerate(token[1:], start=1):
                if ch == "f":
                    force = True
                if ch == "o":
                    if pos == len(token) - 1:
                        i += 1  # 值在下一個 token
                    break  # 其餘字元是值
        else:
            positional.append(token)
        i += 1
    return force, push_all, positional


def refspec_destination(spec):
    """回傳 refspec 的目的分支（小寫、去掉 refs/heads/ 或 heads/）；
    matching refspec（: 或 +:）回傳 "*"；目的地取決於目前分支時回傳 None。"""
    spec = spec.lstrip("+")
    src, colon, dst = spec.rpartition(":")
    if not colon:
        src, dst = spec, ""
    if not dst:
        if colon and not src:
            return "*"
        dst = src
        if dst.lower() in CURRENT_BRANCH_REFS:
            return None
    dst = dst.lower()
    for prefix in ("refs/heads/", "heads/"):
        if dst.startswith(prefix):
            dst = dst[len(prefix) :]
            break
    return dst


def push_violation(call, cwd):
    """push 違規時回傳阻擋原因，否則回傳 None。"""
    force, push_all, positional = parse_push(call.args)
    refspecs = positional[1:]
    if force or any(r.startswith("+") for r in refspecs):
        return FORCE_REASON
    if push_all:
        return PUSH_ALL_REASON
    depends_on_current = not refspecs
    for spec in refspecs:
        dst = refspec_destination(spec)
        if dst is None:
            depends_on_current = True
        elif "*" in dst:
            return PUSH_ALL_REASON
        elif dst in PROTECTED_BRANCHES:
            return PUSH_REASON
    if depends_on_current:
        if call.switches_repo:
            return PUSH_SWITCHED_REASON
        if isinstance(cwd, str) and cwd and current_branch(cwd) in PROTECTED_BRANCHES:
            return PUSH_REASON
    return None


def _short_flags(args, value_chars=""):
    """短選項叢集中的字元；遇到吃值的字元就停止（其餘是值）。"""
    flags = set()
    for token in args:
        if token == "--":
            break
        if token.startswith("-") and not token.startswith("--") and len(token) > 1:
            for ch in token[1:]:
                if ch in value_chars:
                    break
                flags.add(ch)
    return flags


def discards_changes(call):
    """git checkout / restore 整個目錄，或 git stash clear 時回傳 True。"""
    args = call.args
    if call.subcommand == "stash":
        return "clear" in args
    if call.subcommand not in ("checkout", "restore"):
        return False
    if not any(a in WHOLE_TREE_PATHS for a in args):
        return False
    if call.subcommand == "checkout":
        return True
    # restore 只有「明確只動 index」時放行：--staged / -S，而且沒有 --worktree / -W（可縮寫）
    flags = _short_flags(args, value_chars="s")
    staged = "--staged" in args or "S" in flags
    worktree = "W" in flags or any(
        a.startswith("--") and _abbrev_of(a, ("--worktree",), len("--wo")) for a in args
    )
    return not staged or worktree


def rm_violation(argv):
    """argv 中任何位置 basename 是 rm 的 token 都當成起點；目標屬於危險清單時回傳 True。"""
    for i, token in enumerate(argv):
        if basename(token) != "rm":
            continue
        rest, options_done = argv[i + 1 :], False
        for arg in rest:
            if not options_done and arg == "--":
                options_done = True
                continue
            if not options_done and arg.startswith("--"):
                if _abbrev_of(arg, (NO_PRESERVE_ROOT,), NO_PRESERVE_ROOT_MIN_ABBREV):
                    return True
                continue
            if not options_done and arg.startswith("-") and len(arg) > 1:
                continue
            target = arg.lower()
            target = target.rstrip("/") or ("/" if target.startswith("/") else target)
            if target in RM_DANGEROUS_TARGETS:
                return True
    return False


def gh_merge_api(argv):
    for i, token in enumerate(argv):
        if basename(token) == "gh" and any(MERGE_API.search(a) for a in argv[i + 1 :]):
            return True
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
    if not any(may_commit(c) and not c.switches_repo for c in calls):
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
        if GIT_WORD.search(QUOTING.sub("", command)):
            block(
                f"無法解析指令（{exc}），無法確認 git 指令是否安全。請拆成較簡單的指令",
                command,
            )
        calls = []
    if any(defines_alias(c) for c in calls):
        block(
            "不支援在命令中以 -c 定義 git alias（無法確認實際執行的子命令）；請直接寫出子命令",
            command,
        )
    if any(skips_hooks(c) for c in calls):
        block(
            "禁止 --no-verify / git commit -n / -c core.hooksPath 跳過 git hooks；請修正 hook 回報的問題。"
            "若只是 commit 訊息提到這些文字，請用 Write 工具把訊息寫進檔案，再 `git commit -F <檔案>`",
            command,
        )
    if any(unverifiable_config(c) for c in calls):
        block(
            "commit / push 帶有無法確認與 hooks 無關的 -c 設定或 GIT_* 環境變數"
            "（可能改變 hooks 或 repo）；請拿掉後再執行",
            command,
        )
    for call in calls:
        if call.subcommand == "push":
            reason = push_violation(call, data.get("cwd"))
            if reason:
                block(reason, command)
        if discards_changes(call):
            block(DISCARD_REASON, command)
    try:
        argvs = walk_argvs(command, WATCH)
    except UnparsableCommand as exc:
        if WATCH.search(QUOTING.sub("", command)):
            block(
                f"無法解析指令（{exc}），無法確認 rm / gh 指令是否安全。請拆成較簡單的指令", command
            )
        argvs = []
    if any(rm_violation(a) for a in argvs):
        block(RM_REASON, command)
    if any(gh_merge_api(a) for a in argvs):
        block(MERGE_PR_REASON, command)
    branch = commit_on_protected_branch(calls, data.get("cwd"))
    if branch:
        block(
            f"目前在 {branch}，不可直接 commit。請先 `git switch -c feat/<主題>`"
            "（或 fix/、chore/）再 commit。若只是搜尋或輸出含 git commit 的文字，請改用 Grep 工具",
            command,
        )
    sys.exit(0)


if __name__ == "__main__":
    main()
