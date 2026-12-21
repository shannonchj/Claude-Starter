"""session_start.py：只輸出少量狀態提示，不寫入任何檔案（含 .git/index）。"""

import json
import os
import shutil
import subprocess

import pytest
from conftest import REPO, run_hook, write

HOOK = REPO / "core" / ".claude" / "hooks" / "session_start.py"
PAYLOAD = {"hook_event_name": "SessionStart", "source": "startup"}

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="需要 git")


def git(repo, *args):
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    git(root, "init", "-q", "-b", "feat/x")
    write(root / "tracked.py", "a = 1\n")
    git(root, "add", "tracked.py")
    git(root, "commit", "-q", "-m", "init")
    write(root / "tracked.py", "a = 2\n")
    write(root / "untracked-secret-name.txt", "x\n")
    write(root / "docs" / "progress.md", "# progress\n")
    git(root, "add", "docs/progress.md")
    git(root, "commit", "-q", "-m", "progress")
    return root


GUARD_COMMAND = '"/usr/bin/python3" -X utf8 "{home}/hooks/block_dangerous_bash.py"'


def bash_hook_settings(command):
    return json.dumps(
        {
            "hooks": {
                "PreToolUse": [
                    {"matcher": "Bash", "hooks": [{"type": "command", "command": command}]}
                ]
            }
        }
    )


@pytest.fixture(autouse=True)
def claude_home(tmp_path, monkeypatch):
    """預設部署了全域 guard；不讀真實的 ~/.claude。"""
    home = tmp_path / "claude-home"
    write(home / "settings.json", bash_hook_settings(GUARD_COMMAND.format(home=home)))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home))
    monkeypatch.delenv("CLAUDE_CODE_REMOTE", raising=False)
    return home


def run(project, payload=PAYLOAD, path=None, **extra):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(project), **extra)
    if path is not None:
        env["PATH"] = path
    return run_hook(HOOK, payload, env=env)


def test_reports_state(repo):
    r = run(repo)
    assert r.returncode == 0, r.stderr
    lines = r.stdout.strip().splitlines()
    assert len(lines) == 2
    assert "feat/x" in lines[0]
    assert "2 個" in lines[0]
    assert "docs/progress.md" in lines[1]


def test_no_file_names(repo):
    out = run(repo).stdout
    assert "tracked.py" not in out
    assert "untracked-secret-name" not in out


@pytest.mark.parametrize("case", ["repo", "plain", "no-progress"])
def test_output_small(repo, tmp_path, case):
    project = {"repo": repo, "plain": tmp_path, "no-progress": tmp_path}[case]
    out = run(project).stdout
    assert len(out.strip().splitlines()) <= 3
    assert len(out) <= 500


def test_at_most_three_lines_with_warning(repo, claude_home):
    (claude_home / "settings.json").unlink()
    lines = run(repo).stdout.strip().splitlines()
    assert len(lines) == 3
    assert "block_dangerous_bash.py" in lines[2]


def test_no_writes(repo):
    def snapshot():
        return {
            p.relative_to(repo).as_posix(): p.read_bytes()
            for p in repo.rglob("*")
            if p.is_file() and "objects" not in p.parts
        }

    before = snapshot()
    assert run(repo).returncode == 0
    assert snapshot() == before


def test_no_progress_hint_without_file(tmp_path):
    out = run(tmp_path).stdout
    assert "progress" not in out


def test_not_git_repo(tmp_path):
    write(tmp_path / "docs" / "progress.md", "x\n")
    r = run(tmp_path)
    assert r.returncode == 0
    assert "branch" not in r.stdout.lower()
    assert "docs/progress.md" in r.stdout


def test_git_missing(repo, tmp_path):
    empty = tmp_path / "empty-bin"
    empty.mkdir()
    r = run(repo, path=str(empty))
    assert r.returncode == 0
    assert r.stderr == ""


@pytest.mark.parametrize("payload", ["not json", "[]"])
def test_malformed_input(repo, payload):
    assert run(repo, payload=payload).returncode == 0


def test_source_does_not_read_progress():
    """只讀 settings 檔（load_settings）；progress 只檢查是否存在。"""
    source = HOOK.read_text(encoding="utf-8")
    assert "open(" not in source
    assert "write_" not in source
    assert source.count("read_text") == 1
    reader = source.split("def load_settings", 1)[1].split("\ndef ", 1)[0]
    assert "read_text" in reader
    assert 'progress.md").is_file()' in source


# ---- 全域 guard 缺席提示 ----


@pytest.mark.parametrize("content", [None, "{not json", "[]", json.dumps({"hooks": {}})])
def test_warns_without_global_guard(tmp_path, claude_home, content):
    path = claude_home / "settings.json"
    path.unlink()
    if content is not None:
        write(path, content)
    r = run(tmp_path)
    assert r.returncode == 0
    assert "block_dangerous_bash.py" in r.stdout
    assert "claude-starter user install" in r.stdout


def test_no_warning_with_global_guard(tmp_path):
    assert "block_dangerous_bash.py" not in run(tmp_path).stdout


def test_project_dir_command_does_not_count(tmp_path, claude_home):
    write(
        claude_home / "settings.json",
        bash_hook_settings('python3 "$CLAUDE_PROJECT_DIR"/.claude/hooks/block_dangerous_bash.py'),
    )
    assert "block_dangerous_bash.py" in run(tmp_path).stdout


def test_no_warning_with_local_guard(tmp_path, claude_home):
    (claude_home / "settings.json").unlink()
    write(
        tmp_path / ".claude" / "settings.local.json",
        bash_hook_settings(
            'sh "$CLAUDE_PROJECT_DIR"/.claude/hooks/run_hook.sh guard block_dangerous_bash.py'
        ),
    )
    assert "block_dangerous_bash.py" not in run(tmp_path).stdout


def test_no_warning_in_cloud(tmp_path, claude_home):
    (claude_home / "settings.json").unlink()
    r = run(tmp_path, CLAUDE_CODE_REMOTE="true")
    assert r.returncode == 0
    assert r.stdout == ""


def test_warning_does_not_write(tmp_path, claude_home):
    (claude_home / "settings.json").unlink()
    run(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["claude-home"]
    assert not claude_home.exists() or not any(claude_home.iterdir())


def test_non_utf8_stdio(repo):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(repo), PYTHONIOENCODING="cp1252")
    r = run_hook(HOOK, PAYLOAD, env=env)
    assert r.returncode == 0, r.stderr
    assert "Traceback" not in r.stderr
