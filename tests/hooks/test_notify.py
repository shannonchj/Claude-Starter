"""notify.py：以假 osascript / notify-send 驗證，只送固定文字。"""

import sys
import time

import pytest
from conftest import REPO, run_hook

HOOK = REPO / "core" / ".claude" / "hooks" / "notify.py"

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="假執行檔使用 POSIX shell script")

FAKE = """#!/bin/sh
echo "${0##*/} $*" >> "$FAKE_LOG"
[ -n "$FAKE_SLEEP" ] && /bin/sleep "$FAKE_SLEEP"
exit "${FAKE_EXIT:-0}"
"""


@pytest.fixture
def env(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    return {"bin": bin_dir, "log": tmp_path / "calls.log"}


def install(env, name):
    exe = env["bin"] / name
    exe.write_text(FAKE, encoding="utf-8")
    exe.chmod(0o755)


def run(env, platform, payload, **extra):
    real = {"PATH": str(env["bin"]), "FAKE_LOG": str(env["log"])}
    real["CLAUDE_STARTER_NOTIFY_PLATFORM"] = platform
    real.update(extra)
    return run_hook(HOOK, payload, env=real)


def calls(env):
    return env["log"].read_text(encoding="utf-8").splitlines() if env["log"].exists() else []


def payload(kind="permission_prompt", **extra):
    data = {"hook_event_name": "Notification", "notification_type": kind}
    data.update(extra)
    return data


def test_macos_permission_prompt(env):
    install(env, "osascript")
    r = run(env, "darwin", payload())
    assert r.returncode == 0
    assert len(calls(env)) == 1
    assert "Claude Code 需要你的確認" in calls(env)[0]


def test_idle_prompt_text(env):
    install(env, "osascript")
    run(env, "darwin", payload("idle_prompt"))
    assert "Claude Code 等待你的回覆" in calls(env)[0]


def test_message_content_not_forwarded(env):
    install(env, "osascript")
    run(env, "darwin", payload(message="secret-task-xyz", title="secret-title"))
    log = "\n".join(calls(env))
    assert "secret-task-xyz" not in log
    assert "secret-title" not in log


def test_linux_notify_send(env):
    install(env, "notify-send")
    r = run(env, "linux", payload())
    assert r.returncode == 0
    assert calls(env) and "Claude Code 需要你的確認" in calls(env)[0]


def test_unsupported_platform_noop(env):
    install(env, "osascript")
    install(env, "notify-send")
    assert run(env, "win32", payload()).returncode == 0
    assert calls(env) == []


def test_tool_missing_noop(env):
    r = run(env, "darwin", payload())
    assert r.returncode == 0
    assert calls(env) == []


@pytest.mark.parametrize("extra", [{"FAKE_EXIT": "1"}, {"FAKE_SLEEP": "5"}])
def test_tool_failure_ignored(env, extra):
    install(env, "osascript")
    start = time.monotonic()
    r = run(env, "darwin", payload(), CLAUDE_STARTER_NOTIFY_TIMEOUT="1", **extra)
    assert r.returncode == 0
    assert time.monotonic() - start < 10


def test_malformed_and_missing_type(env):
    install(env, "osascript")
    assert run(env, "darwin", "not json").returncode == 0
    assert run(env, "darwin", {"hook_event_name": "Notification"}).returncode == 0
    assert "Claude Code 通知" in calls(env)[-1]
