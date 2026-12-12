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
    project = tmp_path / "proj"
    project.mkdir()
    return {
        "PATH": str(bin_dir),
        "FAKE_LOG": str(log),
        "CLAUDE_PROJECT_DIR": str(project),
        "_bin": bin_dir,
        "_log": log,
        "_project": project,
    }


def install(env, name):
    exe = env["_bin"] / name
    exe.write_text(FAKE, encoding="utf-8")
    exe.chmod(0o755)


def run(env, path, payload_extra=None, drop=(), **extra):
    real_env = {k: v for k, v in env.items() if not k.startswith("_") and k not in drop}
    real_env.update(extra)
    payload = {"tool_name": "Edit", "tool_input": {"file_path": path}, **(payload_extra or {})}
    return run_hook(HOOK, payload, env=real_env)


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
    assert calls(env) == ["uv run --quiet --no-sync ruff format a.py"]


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


# ---- 範圍（只處理專案內、非排除目錄的檔案）----


def test_absolute_path_in_project_formatted_relative(env):
    install(env, "ruff")
    path = env["_project"] / "app" / "main.py"
    assert run(env, str(path)).returncode == 0
    assert calls(env) == ["ruff format app/main.py"]


@pytest.mark.parametrize(
    "rel",
    [
        ".claude/hooks/x.py",
        ".github/scripts/review_plan.py",
        ".venv/lib/x.py",
        "venv/lib/x.py",
        "node_modules/pkg/x.py",
        "lib/python3.12/site-packages/x.py",
    ],
)
def test_excluded_dirs_not_formatted(env, rel):
    install(env, "ruff")
    install(env, "uv")
    r = run(env, str(env["_project"] / rel))
    assert r.returncode == 0
    assert calls(env) == []
    assert r.stdout == ""


def test_outside_project_not_formatted(env, tmp_path):
    install(env, "ruff")
    assert run(env, str(tmp_path / "elsewhere" / "x.py")).returncode == 0
    assert run(env, "../x.py").returncode == 0
    assert calls(env) == []


def test_symlink_out_of_project_not_formatted(env, tmp_path):
    install(env, "ruff")
    outside = tmp_path / "outside"
    outside.mkdir()
    (env["_project"] / "link").symlink_to(outside, target_is_directory=True)
    assert run(env, str(env["_project"] / "link" / "x.py")).returncode == 0
    assert calls(env) == []


def test_no_project_dir_not_formatted(env):
    install(env, "ruff")
    assert run(env, "a.py", drop=("CLAUDE_PROJECT_DIR",)).returncode == 0
    assert calls(env) == []


def test_cwd_used_without_project_env(env):
    install(env, "ruff")
    path = str(env["_project"] / "a.py")
    payload = {"cwd": str(env["_project"])}
    assert run(env, path, payload_extra=payload, drop=("CLAUDE_PROJECT_DIR",)).returncode == 0
    assert calls(env) == ["ruff format a.py"]


def test_project_env_preferred_over_cwd(env, tmp_path):
    install(env, "ruff")
    other = tmp_path / "other"
    other.mkdir()
    path = str(other / "a.py")
    assert run(env, path, payload_extra={"cwd": str(other)}).returncode == 0
    assert calls(env) == []


def test_runs_in_project_dir(env):
    exe = env["_bin"] / "ruff"
    exe.write_text('#!/bin/sh\npwd >> "$FAKE_LOG"\n', encoding="utf-8")
    exe.chmod(0o755)
    assert run(env, "a.py").returncode == 0
    assert calls(env) == [str(env["_project"].resolve())]


# ---- ruff 不在專案依賴中 ----


def test_uv_failed_to_spawn_is_not_an_error(env):
    install(env, "uv")
    output = "error: Failed to spawn: `ruff`\n  cause: No such file or directory (os error 2)"
    r = run(env, "a.py", FAKE_EXIT="2", FAKE_OUTPUT=output)
    assert r.returncode == 0, r.stderr
    context = json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]
    assert "ruff 不在專案依賴中" in context and "a.py" in context
    assert "Failed to spawn: `ruff`" in context


def test_uv_other_failure_reported(env):
    install(env, "uv")
    r = run(env, "a.py", FAKE_EXIT="1", FAKE_OUTPUT="error: x")
    assert r.returncode == 2
    assert "ruff format 失敗" in r.stderr and "error: x" in r.stderr


def test_ruff_spawn_message_without_uv_still_reported(env):
    install(env, "ruff")
    r = run(env, "a.py", FAKE_EXIT="2", FAKE_OUTPUT="Failed to spawn")
    assert r.returncode == 2
