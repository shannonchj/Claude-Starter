"""以 PATH 中的假 ruff / uv 執行 hook，不需要真的安裝 ruff。"""

import json
import sys

import pytest
from conftest import REPO, run_hook

HOOK = REPO / "stacks" / "python-fastapi" / "hooks" / "ruff_format.py"

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="假執行檔使用 POSIX shell script")

FAKE = """#!/bin/sh
echo "${0##*/} $*" >> "$FAKE_LOG"
[ -n "$FAKE_SLEEP" ] && /bin/sleep "$FAKE_SLEEP"
[ -n "$FAKE_OUTPUT" ] && echo "$FAKE_OUTPUT" >&2
exit "${FAKE_EXIT:-0}"
"""


@pytest.fixture
def env(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    return {"PATH": str(bin_dir), "FAKE_LOG": str(log), "_bin": bin_dir, "_log": log}


def install(env, name):
    exe = env["_bin"] / name
    exe.write_text(FAKE, encoding="utf-8")
    exe.chmod(0o755)


def run(env, path, **extra):
    real_env = {k: v for k, v in env.items() if not k.startswith("_")}
    real_env.update(extra)
    return run_hook(HOOK, {"tool_name": "Edit", "tool_input": {"file_path": path}}, env=real_env)


def calls(env):
    log = env["_log"]
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def test_format_only(env):
    install(env, "ruff")
    r = run(env, "a.py")
    assert r.returncode == 0, r.stderr
    assert calls(env) == ["ruff format a.py"]


def test_prefers_uv(env):
    install(env, "ruff")
    install(env, "uv")
    assert run(env, "a.py").returncode == 0
    assert calls(env) == ["uv run --quiet ruff format a.py"]


@pytest.mark.parametrize("path", ["a.md", "a.json", "py", ""])
def test_non_python_ignored(env, path):
    install(env, "ruff")
    assert run(env, path).returncode == 0
    assert calls(env) == []


def test_ruff_failure_reported(env):
    install(env, "ruff")
    r = run(env, "a.py", FAKE_EXIT="2", FAKE_OUTPUT="error: x")
    assert r.returncode == 2
    assert "ruff format 失敗" in r.stderr
    assert "error: x" in r.stderr


def test_timeout_reported(env):
    install(env, "ruff")
    r = run(env, "a.py", FAKE_SLEEP="3", CLAUDE_STARTER_RUFF_TIMEOUT="1")
    assert r.returncode == 2
    assert "逾時" in r.stderr


def test_tool_missing_reported(env):
    r = run(env, "a.py")
    assert r.returncode == 0
    out = json.loads(r.stdout)
    assert out["hookSpecificOutput"]["hookEventName"] == "PostToolUse"
    assert "未安裝 ruff" in out["hookSpecificOutput"]["additionalContext"]


@pytest.mark.parametrize("payload", ["not json", "[]"])
def test_malformed_input_is_noop(env, payload):
    install(env, "ruff")
    real_env = {k: v for k, v in env.items() if not k.startswith("_")}
    r = run_hook(HOOK, payload, env=real_env)
    assert r.returncode == 0
    assert calls(env) == []


def test_tool_missing_with_non_utf8_stdio(env):
    r = run(env, "a.py", PYTHONIOENCODING="cp1252")
    assert r.returncode == 0, r.stderr
    assert "Traceback" not in r.stderr
