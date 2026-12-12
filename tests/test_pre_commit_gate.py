"""本 repo 自用的 commit 關卡（.claude/hooks/pre_commit_gate.py）。

在 tmp git repo 中測試，verify 指令以 CLAUDE_STARTER_GATE_VERIFY 換成假的指令，不會真的跑 verify。
"""

import json
import os
import subprocess
import sys

import pytest
from conftest import REPO, run_hook

HOOK = REPO / ".claude" / "hooks" / "pre_commit_gate.py"
PASS = f'"{sys.executable}" -c "pass"'
FAIL = f'"{sys.executable}" -c "print(\'lint: FAIL\'); raise SystemExit(1)"'


def git(cwd, *args):
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "feat/x")
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    git(tmp_path, "add", "a.py")
    return tmp_path


def gate(command, cwd, verify=PASS):
    env = dict(os.environ, CLAUDE_STARTER_GATE_VERIFY=verify)
    payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd)}
    return run_hook(HOOK, payload, env=env)


def stage(repo, name, text):
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    git(repo, "add", "-f", name)


def test_registered_in_repo_settings():
    settings = json.loads((REPO / ".claude" / "settings.json").read_text(encoding="utf-8"))
    commands = [
        h["command"]
        for entry in settings["hooks"]["PreToolUse"]
        if entry["matcher"] == "Bash"
        for h in entry["hooks"]
    ]
    assert any("pre_commit_gate.py" in c for c in commands)


@pytest.mark.parametrize(
    "command",
    [
        "git status",
        "git push -u origin feat/x",
        "ls",
        "cat <<EOF\ngit commit -m x\nEOF",
        "python3 - <<'EOF'\nprint(\"don't git commit\")\nEOF",
        "ls /x/.git commit",
    ],
)
def test_ignores_non_commit(tmp_path, command):
    # tmp_path 不是 git repo：非 commit 指令不會碰 git
    assert gate(command, tmp_path, verify=FAIL).returncode == 0


def test_allows_clean_commit(repo):
    r = gate('git commit -m "feat: x"', repo)
    assert r.returncode == 0, r.stderr


def test_blocks_when_verify_fails(repo):
    r = gate("git commit -m x", repo, verify=FAIL)
    assert r.returncode == 2
    assert "verify 未通過" in r.stderr
    assert "lint: FAIL" in r.stderr


def test_blocks_when_verify_tool_missing(repo):
    r = gate("git commit -m x", repo, verify="no-such-tool-xyz verify")
    assert r.returncode == 2
    assert "找不到 no-such-tool-xyz" in r.stderr


@pytest.mark.parametrize("name", [".env", "config/prod.pem", "secrets/token.txt", "id_rsa"])
def test_blocks_staged_secret_file(repo, name):
    stage(repo, name, "x\n")
    r = gate("git commit -m x", repo)
    assert r.returncode == 2
    assert name in r.stderr


def test_allows_env_example(repo):
    stage(repo, ".env.example", "API_KEY=\n")
    assert gate("git commit -m x", repo).returncode == 0


@pytest.mark.parametrize(
    "content",
    [
        "-----BEGIN RSA PRIVATE KEY-----",
        "key = 'AKIA" + "ABCDEFGHIJKLMNOP'",
        "token = 'ghp_" + "a" * 36 + "'",
        "SLACK = 'xoxb-" + "1234567890-abc'",
    ],
)
def test_blocks_staged_secret_content(repo, content):
    stage(repo, "b.py", content + "\n")
    r = gate("git commit -m x", repo)
    assert r.returncode == 2
    assert "b.py" in r.stderr


def test_allows_docs_mentioning_patterns(repo):
    stage(repo, "doc.md", "掃描 `PRIVATE KEY-----`、`AKIA` 開頭、`ghp_` 前綴\n")
    assert gate("git commit -m x", repo).returncode == 0


@pytest.mark.parametrize("payload", ["not json", "[1]", '{"tool_input": {"command": 1}}'])
def test_malformed_input_fails_closed(payload):
    r = run_hook(HOOK, payload)
    assert r.returncode == 2
    assert "已阻擋" in r.stderr


@pytest.mark.parametrize(
    "command",
    [
        "git -c x=y commit -m x",
        "git --no-pager commit -m x",
        "git -P commit -m x",
        "git -C . commit -m x",
        'git -c user.name="a b" commit -m x',
        "git --git-dir .git commit -m x",
        "git --namespace foo commit -m x",
        "/usr/bin/git commit -m x",
        '"git" commit -m x',
        "sudo git commit -m x",
        "git add a.py && git commit -m x",
        "git commit -F - <<'EOF'\nfeat: don't\nEOF",
        'git commit -m "unclosed',  # 無法解析但含 git：照常檢查
        "timeout 600 git commit -m x",
        "bash -c 'git commit -m x'",
        "git commit -m x 2>&1 | tail -3",
        'echo "git commit -m x"',  # 字串提到 git commit：寧可多跑一次關卡
        "git -c alias.ci=commit ci -m x",
    ],
)
def test_global_options_still_gated(repo, command):
    r = gate(command, repo, verify=FAIL)
    assert r.returncode == 2
    assert "verify 未通過" in r.stderr


def test_allows_committing_removal_of_secret_file(repo):
    stage(repo, ".env", "API_KEY=x\n")
    git(repo, "commit", "-q", "-m", "oops")
    git(repo, "rm", "-q", "--cached", ".env")
    r = gate("git commit -m untrack", repo)
    assert r.returncode == 0, r.stderr


def test_settings_command_fails_closed():
    settings = json.loads((REPO / ".claude" / "settings.json").read_text(encoding="utf-8"))
    commands = [
        h["command"]
        for entry in settings["hooks"]["PreToolUse"]
        for h in entry["hooks"]
        if "pre_commit_gate.py" in h["command"]
    ]
    assert commands and all(c.rstrip().endswith("|| exit 2") for c in commands)
