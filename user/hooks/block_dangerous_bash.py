#!/usr/bin/env python3
"""全域 PreToolUse hook (Bash)：攔截常見危險指令。exit 2 = 阻擋，stderr 內容會回饋給 Claude。

由 `scripts/install_user.py` 安裝到 ~/.claude/hooks/，用絕對路徑的 Python 直接執行（不經過 sh），只用標準庫。
放在全域層而不是專案層：專案 `.claude/settings.json` 註冊 Bash 的 PreToolUse hook 時，內建 /steward 的
watch 會拒絕啟動（腳本在 checkout 裡，合併 PR 就可能改掉它）。
這是 heuristic guard，不是 sandbox，已知繞過方式見 core/.claude/hooks/README.md。
- git commit 相關判斷（main/master 上 commit、--no-verify、commit -n）：先用 shlex 切 token 再判斷
- 內建 /steward（/ship）watch 的 `git -c core.hooksPath=/dev/null <fetch|merge|commit|push>`：只在 repo 沒有任何
  git hook（core.hooksPath 未設定、hooks 資料夾只有 *.sample）時不算跳過 hooks；其他規則照常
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
# 內建 /steward（/ship）watch 期間 Claude 的 git 指令寫法（code.claude.com/docs/en/ship-command）。
# 只在整個命令恰好是 `git -c core.hooksPath=<null> <子命令> ...`、且 cwd 的 repo 沒有任何 git hook
# 會被跳過時放行；其他規則（main 上 commit、force push、--no-verify 等）照常檢查
WATCH_HOOKS_PATHS = ("core.hooksPath=/dev/null", "core.hooksPath=//./NUL")
WATCH_SUBCOMMANDS = ("fetch", "merge", "commit", "push")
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


def should_recurse(token):
    """參數字串去掉引號與反斜線後含 git 字樣、且含空白或 shell 分界字元時，當成可能被執行的命令。"""
    return GIT_WORD.search(QUOTING.sub("", token)) is not None and bool(COMMAND_CHARS.search(token))


def git_invocations(command, depth=0, env=()):
    """回傳命令中每個 git 呼叫。巢狀過深時丟出 UnparsableCommand；shlex 無法解析時改用備援切詞。

    - 單一指令中任何位置 basename 是 git 的 token 都當成 git 呼叫的起點，前綴不必列舉
    - 任何指令的參數字串（should_recurse 為真者）一律遞迴解析，沒有例外清單
    - 命令中任何位置的 GIT_*=... 賦值（不在 SAFE_GIT_ENV）都附加到這一層與巢狀的每個 git 呼叫
    """
    if depth > MAX_DEPTH:
        raise UnparsableCommand("巢狀字串過深")
    try:
        commands = split_commands(command)
    except UnparsableCommand:
        commands = fallback_commands(command)
    env = tuple(env) + tuple(
        "env:" + token
        for argv in commands
        for token in argv
        if (m := GIT_ENV_ASSIGNMENT.match(token)) and m.group(1) not in SAFE_GIT_ENV
    )
    calls = []
    for argv in commands:
        for i, token in enumerate(argv):
            if basename(token) == "git":
                calls.extend(parse_git(argv[i:], env))
            if should_recurse(token):
                calls.extend(git_invocations(token, depth + 1, env))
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
    return any(config_key(c) == "core.hookspath" for c in call.config)


def skips_hooks(call, null_hooks_ok=False):
    """null_hooks_ok：已確認是 watch 寫法且 repo 沒有 git hook，hooksPath 不算跳過。"""
    if call.subcommand in ("commit", "push") and overrides_hooks_path(call) and not null_hooks_ok:
        return True  # -c core.hooksPath=... 等同 --no-verify
    if call.subcommand == "commit":
        return commit_skips_hooks(call.args)
    if call.subcommand == "push":
        return push_skips_hooks(call.args)
    return False


# ---------------------------------------------------------------- /ship watch


def watch_form(command):
    """整個命令恰好是一個 `git -c core.hooksPath=<null> <fetch|merge|commit|push> ...` 時回傳該 -c 值。

    不接受前綴（env、sudo、路徑形式的 git）、串接、子 shell、其他全域選項或第二個 -c：
    只列舉 watch 實際的寫法，其他一律回傳 None（照原規則阻擋）。
    """
    try:
        commands = split_commands(command)
    except UnparsableCommand:
        return None
    if len(commands) != 1:
        return None
    argv = commands[0]
    if (
        len(argv) >= 4
        and argv[0] == "git"
        and argv[1] == "-c"
        and argv[2] in WATCH_HOOKS_PATHS
        and argv[3] in WATCH_SUBCOMMANDS
    ):
        return argv[2]
    return None


def run_git(cwd, *args):
    return subprocess.run(
        ["git", "--no-optional-locks", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )


def git_hooks_may_run(cwd):
    """cwd 的 repo 有任何可能被跳過的 git hook 時回傳 True；無法確認時也回傳 True（多擋）。

    沒有 hook 的條件：`core.hooksPath` 沒有設定，且 `git rev-parse --git-path hooks` 的資料夾
    不存在或只有 `*.sample` 檔案。
    """
    if not isinstance(cwd, str) or not cwd:
        return True
    try:
        config = run_git(cwd, "config", "--get", "core.hooksPath")
        if config.returncode != 1 or config.stdout.strip():
            return True  # 有設定（含空字串）或 git 出錯
        path = run_git(cwd, "rev-parse", "--git-path", "hooks")
        if path.returncode != 0 or not path.stdout.strip():
            return True
    except (OSError, subprocess.SubprocessError):
        return True
    hooks = os.path.join(cwd, path.stdout.strip())
    try:
        entries = os.listdir(hooks)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return any(
        not (name.endswith(".sample") and os.path.isfile(os.path.join(hooks, name)))
        for name in entries
    )


REMOTE_NAME = re.compile(r"^[A-Za-z0-9._-]+$")
# 沒寫目標（或只寫來源）時 git 推到遠端同名分支的 push.default；未設定時為 simple
SAME_NAME_PUSH_DEFAULTS = (None, "simple", "current")


def git_config_value(cwd, key):
    """回傳 (是否確定, 值)。未設定時 (True, None)；git 出錯時 (False, None)。"""
    try:
        r = run_git(cwd, "config", "--get", key)
    except (OSError, subprocess.SubprocessError):
        return False, None
    if r.returncode == 1 and not r.stdout.strip():
        return True, None
    if r.returncode == 0:
        return True, r.stdout.strip()
    return False, None


def has_push_mapping(cwd):
    """remote.<name>.push 或 remote.<name>.mirror 有設定（會改變推送目標）或無法確認時回傳 True。"""
    try:
        r = run_git(cwd, "config", "--get-regexp", r"^remote\..*\.(push|mirror)$")
    except (OSError, subprocess.SubprocessError):
        return True
    return not (r.returncode == 1 and not r.stdout.strip())


def is_protected_name(name):
    for prefix in ("refs/heads/", "heads/"):
        name = name.removeprefix(prefix)
    return name in PROTECTED_BRANCHES or name.upper() == "HEAD"


def watch_push_is_safe(args, cwd):
    """watch 的 push 只在確定會推到「遠端同名的目前分支」時放行（列舉安全的一方）：

    - 寫法只能是 `push`、`push <remote>`、`push <remote> <目前分支>`、`push <remote> refs/heads/<目前分支>`，
      或 refspec `push <remote> <目前分支>:<目前分支>`（watch 實際的寫法；冒號兩邊各自可寫成 refs/heads/<目前分支>）；
      不帶任何選項，remote 只能是名稱（英數、`.`、`_`、`-`），來源與目標都必須等於目前分支
      （`+` 開頭、`HEAD:`、兩邊不同名都不放行）
    - 目前分支存在（非 detached HEAD）且不是 main / master（含 `heads/main` 這類寫法）
    - 沒有 `remote.*.push`、`remote.*.mirror` 設定；`push.default` 未設定或為 simple / current
      （不寫目標時才會推到同名分支；upstream、matching 可能推到 main）
    RULES 的 regex 要求 `git push` 相連，夾了 -c 就比對不到，所以這裡逐 token 檢查。"""
    if len(args) > 2 or any(token.startswith("-") for token in args):
        return False
    if args and not REMOTE_NAME.match(args[0]):
        return False
    branch = current_branch(cwd)
    if branch is None or is_protected_name(branch):
        return False
    names = (branch, "refs/heads/" + branch)
    if len(args) == 2:
        source, colon, destination = args[1].partition(":")
        if source not in names or (colon and destination not in names):
            return False
    if has_push_mapping(cwd):
        return False
    known, push_default = git_config_value(cwd, "push.default")
    return known and push_default in SAME_NAME_PUSH_DEFAULTS


def is_watch_call(call, watch, cwd=None):
    if not (
        watch is not None
        and call.config == (watch,)
        and call.subcommand in WATCH_SUBCOMMANDS
        and not call.switches_repo
    ):
        return False
    return call.subcommand != "push" or watch_push_is_safe(call.args, cwd)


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
    cwd = data.get("cwd")
    watch = watch_form(command)
    hooked_watch = None
    if watch is not None and git_hooks_may_run(cwd):
        hooked_watch, watch = watch, None
    if any(skips_hooks(c, is_watch_call(c, watch, cwd)) for c in calls):
        # 沒有 git hook 就會放行的 watch 寫法：說明原因，watch 才不會誤判為 guard 不穩定（M38）
        if hooked_watch is not None and all(
            is_watch_call(c, hooked_watch, cwd) and not skips_hooks(c, True)
            for c in calls
            if skips_hooks(c, False)
        ):
            block(
                "這個 repo 有 git hook（.git/hooks 下有非 *.sample 的檔案，或設定了 core.hooksPath），"
                "watch 不能用 -c core.hooksPath 跳過；沒有 git hook 時才放行。"
                "請不要換寫法重試，把修正留在本機，並在 PR 留言交給使用者處理",
                command,
            )
        block(
            "禁止 --no-verify / git commit -n / -c core.hooksPath 跳過 git hooks；請修正 hook 回報的問題。"
            "若只是 commit 訊息提到這些文字，請用 Write 工具把訊息寫進檔案，再 `git commit -F <檔案>`",
            command,
        )
    if any(unverifiable_config(c) and not is_watch_call(c, watch, cwd) for c in calls):
        block(
            "commit / push 帶有無法確認與 hooks 無關的 -c 設定或 GIT_* 環境變數"
            "（可能改變 hooks 或 repo）；請拿掉後再執行",
            command,
        )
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
