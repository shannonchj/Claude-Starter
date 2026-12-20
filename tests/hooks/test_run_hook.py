"""run_hook.sh：在受控的 PATH 下測試直譯器選擇與 exit code 對應。"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import REPO

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="POSIX sh；Windows 見 M25")

HOOKS = REPO / "core" / ".claude" / "hooks"
REAL_PYTHON = os.path.realpath(sys.executable)
DANGEROUS = {"tool_name": "Bash", "tool_input": {"command": "git push --force origin feat/x"}}
SAFE = {"tool_name": "Bash", "tool_input": {"command": "git status"}}
# 啟動器本身需要的指令；刻意不含任何 python
TOOLS = ("cat", "dirname", "uname")


@pytest.fixture
def env(tmp_path: Path):
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    shutil.copy2(HOOKS / "run_hook.sh", hooks)
    # 啟動器測試只需要一支會阻擋的 guard 腳本；block_dangerous_bash.py 已移到全域層，這裡借用它
    shutil.copy2(REPO / "user" / "hooks" / "block_dangerous_bash.py", hooks)
    (hooks / "crash.py").write_text("import sys\nsys.exit(1)\n", encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in TOOLS:
        found = shutil.which(tool)
        assert found, tool
        (bin_dir / tool).symlink_to(found)
    return hooks, bin_dir


def link_python(bin_dir: Path, name: str) -> None:
    (bin_dir / name).symlink_to(REAL_PYTHON)


def fake_python(bin_dir: Path, name: str, probe_rc: int, run_rc: int) -> None:
    """模擬 Python 2 或 Microsoft Store 假指令：版本探測與執行都失敗。"""
    script = bin_dir / name
    script.write_text(
        f'#!/bin/sh\nif [ "$1" = "-c" ]; then exit {probe_rc}; fi\nexit {run_rc}\n',
        encoding="utf-8",
    )
    script.chmod(0o755)


def run(hooks: Path, bin_dir: Path, mode: str, script: str, payload, extra_env=None):
    environment = {"PATH": str(bin_dir)}
    environment.update(extra_env or {})
    return subprocess.run(
        ["/bin/sh", str(hooks / "run_hook.sh"), mode, script],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=environment,
        timeout=30,
        check=False,
    )


@pytest.mark.parametrize("name", ["python3", "python"])
def test_runs_with_available_python(env, name):
    hooks, bin_dir = env
    link_python(bin_dir, name)
    blocked = run(hooks, bin_dir, "guard", "block_dangerous_bash.py", DANGEROUS)
    assert blocked.returncode == 2, blocked.stderr
    assert "force push" in blocked.stderr
    allowed = run(hooks, bin_dir, "guard", "block_dangerous_bash.py", SAFE)
    assert allowed.returncode == 0, allowed.stderr


def test_no_python_guard_blocks_soft_allows(env):
    hooks, bin_dir = env
    guard = run(hooks, bin_dir, "guard", "block_dangerous_bash.py", SAFE)
    assert guard.returncode == 2
    assert "找不到 Python 3.9 以上的直譯器" in guard.stderr
    assert "CLAUDE_STARTER_PYTHON" in guard.stderr
    soft = run(hooks, bin_dir, "soft", "block_dangerous_bash.py", SAFE)
    assert soft.returncode == 0
    assert "略過 hook" in soft.stderr


def test_unusable_python_is_skipped(env):
    """python 是 Python 2 / 假指令時不能拿來執行（-X 在 Python 2 會 exit 2，看起來像阻擋）。"""
    hooks, bin_dir = env
    fake_python(bin_dir, "python", probe_rc=1, run_rc=2)
    result = run(hooks, bin_dir, "guard", "block_dangerous_bash.py", SAFE)
    assert result.returncode == 2
    assert "找不到 Python 3.9 以上的直譯器" in result.stderr


def test_unusable_python_falls_back_to_next(env):
    hooks, bin_dir = env
    fake_python(bin_dir, "python", probe_rc=1, run_rc=2)
    link_python(bin_dir, "python3")
    result = run(hooks, bin_dir, "guard", "block_dangerous_bash.py", SAFE)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(("mode", "expected"), [("guard", 2), ("soft", 0)])
def test_script_crash(env, mode, expected):
    hooks, bin_dir = env
    link_python(bin_dir, "python3")
    result = run(hooks, bin_dir, mode, "crash.py", SAFE)
    assert result.returncode == expected
    assert "異常結束（exit 1" in result.stderr


def test_override_env_takes_priority(env, tmp_path):
    hooks, bin_dir = env
    fake_python(bin_dir, "python3", probe_rc=1, run_rc=1)
    custom = tmp_path / "custom"
    custom.mkdir()
    link_python(custom, "mypython")
    result = run(
        hooks,
        bin_dir,
        "guard",
        "block_dangerous_bash.py",
        DANGEROUS,
        {"CLAUDE_STARTER_PYTHON": str(custom / "mypython")},
    )
    assert result.returncode == 2
    assert "force push" in result.stderr


@pytest.mark.parametrize("args", [["block", "block_dangerous_bash.py"], ["guard", "missing.py"]])
def test_bad_arguments_block(env, args):
    hooks, bin_dir = env
    link_python(bin_dir, "python3")
    result = run(hooks, bin_dir, *args, SAFE)
    assert result.returncode == 2
