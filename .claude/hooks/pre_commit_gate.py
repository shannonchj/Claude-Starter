#!/usr/bin/env python3
"""本 repo 自用的 PreToolUse hook（Bash）：git commit 前的關卡。exit 2 = 阻擋，stderr 回饋給 Claude。

只在指令含 `git commit` 時動作（判斷沿用 core/.claude/hooks/block_dangerous_bash.py 的
git_invocations()，heredoc 本文與字串裡的 `git commit` 不算），依序：
1. staged 檔名：沿用 user/hooks/guard_secrets.py 的 is_secret()（機密模式的唯一來源）
2. staged diff 新增的行：私鑰、AWS access key、GitHub / Slack token
3. `uv run python scripts/verify.py verify` 全部通過

Claude 透過 Bash 下的 git commit 都會經過這裡，包括 /ship watch 期間 Claude 的 commit。內建 /ship 自己的 commit 與 push 由 Claude Code 直接執行，不觸發 PreToolUse hooks，不會經過這裡。本 repo 是公開 repo，/ship 不會自己 commit，只推送既有 commit 並開 PR。
限制：verify 檢查的是工作目錄，不是 staged 快照；`git commit -a`、`git commit <path>`
會在 hook 之後才 stage，檔案檢查看不到那些檔案（verify 仍會檢查）。
環境變數 CLAUDE_STARTER_GATE_VERIFY 可覆寫 verify 指令（測試用，以空白切分）。
"""

import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SECRET_CONTENT = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "私鑰"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "AWS access key"),
    (re.compile(r"\bghp_[A-Za-z0-9]{36}\b"), "GitHub token"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{22,}"), "GitHub token"),
    (re.compile(r"\bxox[bp]-[A-Za-z0-9-]{10,}"), "Slack token"),
]
VERIFY_TIMEOUT = 540  # settings.json 的 hook timeout 是 600 秒
OUTPUT_TAIL = 40


def use_utf8_stdio():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def block(message):
    print(f"已阻擋（commit 關卡）：{message}", file=sys.stderr)
    sys.exit(2)


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_is_secret():
    return load_module("guard_secrets", REPO / "user" / "hooks" / "guard_secrets.py").is_secret


def is_commit(command):
    """沿用模板 hook 的 git 指令解析（git 指令判斷的唯一來源）。

    會切換 repo 的 -C、--git-dir 也算，檢查 cwd 的 repo，寧可多跑一次關卡；
    指令無法解析（引號未配對）但含 git 字樣時也算。
    """
    parser = load_module(
        "block_dangerous_bash", REPO / "core" / ".claude" / "hooks" / "block_dangerous_bash.py"
    )
    try:
        calls = parser.git_invocations(command)
    except parser.UnparsableCommand:
        return parser.GIT_WORD.search(parser.QUOTING.sub("", command)) is not None
    return any(parser.may_commit(c) for c in calls)


def git(cwd, *args):
    r = subprocess.run(
        ["git", "--no-optional-locks", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    if r.returncode != 0:
        block(f"git {' '.join(args)} 失敗：{r.stderr.strip()}")
    return r.stdout


def check_staged(top):
    is_secret = load_is_secret()
    names = [
        n
        for n in git(top, "diff", "--cached", "--name-only", "--diff-filter=d", "-z").split("\0")
        if n
    ]
    hits = [n for n in names if is_secret(n)]
    if hits:
        block(f"staged 檔案含機密檔：{', '.join(hits)}。請 `git restore --staged -- <path>` 移除")
    diff = git(top, "diff", "--cached", "-U0", "--no-color", "--no-ext-diff")
    current = ""
    for line in diff.splitlines():
        if line.startswith("+++ "):
            current = line[6:] if line.startswith("+++ b/") else line[4:]
        elif line.startswith("+"):
            for pattern, label in SECRET_CONTENT:
                if pattern.search(line):
                    block(f"{current} 的新增內容疑似含{label}，請移除後再 commit")


def run_verify(top):
    override = os.environ.get("CLAUDE_STARTER_GATE_VERIFY")
    cmd = (
        shlex.split(override)
        if override
        else ["uv", "run", "python", "scripts/verify.py", "verify"]
    )
    try:
        r = subprocess.run(
            cmd,
            cwd=top,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=VERIFY_TIMEOUT,
            check=False,
        )
    except FileNotFoundError:
        block(f"找不到 {cmd[0]}，無法執行 verify。請安裝後再 commit")
    except subprocess.TimeoutExpired:
        block(f"verify 超過 {VERIFY_TIMEOUT} 秒未完成")
    if r.returncode != 0:
        tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-OUTPUT_TAIL:])
        block(
            "verify 未通過，請修正後再 commit（不要用 --no-verify 或其他方式繞過）：\n"
            f"$ {' '.join(cmd)}\n{tail}"
        )


def main():
    use_utf8_stdio()
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, UnicodeDecodeError):
        block("無法解析 hook 輸入（不是 JSON）")
    if not isinstance(data, dict) or not isinstance(data.get("tool_input"), dict):
        block("無法解析 hook 輸入（缺少 tool_input）")
    command = data["tool_input"].get("command", "")
    if not isinstance(command, str):
        block("command 不是字串")
    if not is_commit(command):
        sys.exit(0)
    cwd = data.get("cwd") or os.getcwd()
    top = git(cwd, "rev-parse", "--show-toplevel").strip()
    check_staged(top)
    run_verify(top)
    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except BaseException as exc:  # noqa: BLE001 fail-closed：hook 自身出錯一律阻擋
        print(f"已阻擋（commit 關卡）：pre_commit_gate.py 執行錯誤（{exc!r}）", file=sys.stderr)
        sys.exit(2)
