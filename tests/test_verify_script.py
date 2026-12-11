"""scripts/verify.py：Starter 的 Quality Gate 入口。

在測試中以 VERIFY_SKIP=test 排除 test task，避免 pytest 內再跑完整 pytest。
"""

import os
import subprocess
import sys

import pytest
from conftest import REPO, write

SCRIPT = REPO / "scripts" / "verify.py"


def verify(*args, root=None, skip="test", path=None):
    env = dict(os.environ)
    env["VERIFY_SKIP"] = f"{skip},user-drift"
    if root is not None:
        env["VERIFY_ROOT"] = str(root)
    if path is not None:
        env["PATH"] = path
    return subprocess.run(
        [sys.executable, "-X", "utf8", str(SCRIPT), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=300,
        check=False,
    )


@pytest.fixture
def mini_repo(tmp_path):
    root = tmp_path / "repo"
    write(root / "pyproject.toml", '[tool.ruff]\nline-length = 100\ntarget-version = "py39"\n')
    write(root / "ok.py", "X = 1\n")
    return root


def test_verify_all_pass_on_repo():
    r = verify("verify")
    assert r.returncode == 0, r.stdout + r.stderr
    for task in ("format-check", "lint", "validate-template"):
        assert f"{task}: PASS" in r.stdout
    assert "test: NOT RUN" in r.stdout
    assert "test: PASS" not in r.stdout
    assert "type-check: NOT CONFIGURED" in r.stdout


def test_lint_failure_reported(mini_repo):
    write(mini_repo / "bad.py", "import os\n")
    r = verify("lint", root=mini_repo)
    assert r.returncode == 1
    assert "bad.py" in r.stdout
    assert "lint: FAIL" in r.stdout


def test_format_check_does_not_modify(mini_repo):
    bad = write(mini_repo / "ugly.py", "x=1\n")
    r = verify("format-check", root=mini_repo)
    assert r.returncode == 1
    assert "format-check: FAIL" in r.stdout
    assert bad.read_text(encoding="utf-8") == "x=1\n"


def test_missing_tool_fails(mini_repo, tmp_path):
    empty = tmp_path / "empty-bin"
    empty.mkdir()
    r = verify("lint", root=mini_repo, path=str(empty))
    assert r.returncode == 1
    assert "缺少工具" in r.stdout
    assert "lint: FAIL" in r.stdout
    assert "PASS" not in r.stdout


def test_verify_continues_and_summarizes(mini_repo):
    write(mini_repo / "ugly.py", "x=1\n")  # format-check 失敗，但 lint 乾淨
    r = verify("verify", root=mini_repo, skip="test,validate-template")
    assert r.returncode == 1
    summary = r.stdout[r.stdout.rindex("== 摘要 ==") :]
    assert "format-check: FAIL" in summary
    assert "lint: PASS" in summary
    assert "validate-template: NOT RUN" in summary
    assert "test: NOT RUN" in summary


@pytest.mark.parametrize("broken", ["claude-starter.json", "settings.json"])
def test_user_drift_error_only_warns(mini_repo, tmp_path, broken):
    home = tmp_path / "claude-home"
    write(home / "claude-starter.json", '{"python": "py"}')
    write(home / broken, "{壞掉")
    env = dict(os.environ, VERIFY_SKIP="test,validate-template", VERIFY_ROOT=str(mini_repo))
    env["CLAUDE_CONFIG_DIR"] = str(home)
    env.pop("CI", None)
    r = subprocess.run(
        [sys.executable, "-X", "utf8", str(SCRIPT), "verify"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=300,
        check=False,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert "== 摘要 ==" in r.stdout
    assert "user-drift: WARN（檢查失敗" in r.stdout


def test_unknown_task():
    r = verify("nope")
    assert r.returncode == 2
    for task in ("test", "lint", "format-check", "validate-template", "verify"):
        assert task in r.stderr


def test_validate_template_scope():
    r = verify("validate-template")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "tests/test_template_structure.py" in r.stdout
    assert "tests/test_skill_contracts.py" in r.stdout
    assert "tests/unit" not in r.stdout


def test_readme_lists_tasks():
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    for task in ("verify", "test", "lint", "format-check", "validate-template"):
        assert f"uv run python scripts/verify.py {task}" in readme, task


def test_non_utf8_stdout_does_not_crash(mini_repo):
    """Windows 上 stdout 導向 pipe 時預設為 cp1252（M8 CI 失敗原因）。"""
    env = dict(os.environ, VERIFY_SKIP="test,validate-template", VERIFY_ROOT=str(mini_repo))
    env["PYTHONIOENCODING"] = "cp1252"
    env.pop("PYTHONUTF8", None)
    r = subprocess.run(
        [sys.executable, str(SCRIPT), "verify"],
        capture_output=True,
        env=env,
        timeout=300,
        check=False,
    )
    out = r.stdout.decode("utf-8", errors="replace")
    assert r.returncode == 0, out + r.stderr.decode("utf-8", errors="replace")
    assert "== 摘要 ==" in out
