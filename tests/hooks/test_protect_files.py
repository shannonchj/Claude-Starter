import pytest
from conftest import REPO, run_hook

HOOK = REPO / "core" / ".claude" / "hooks" / "protect_files.py"


def call(tool, path, key="file_path"):
    return run_hook(HOOK, {"tool_name": tool, "tool_input": {key: path}})


@pytest.mark.parametrize(
    "path",
    [
        ".env",
        "./config/.env.local",
        "/home/u/.ssh/id_rsa",
        "certs/a.pem",
        "secrets/x.txt",
        "src/../.env",
        "deploy/prod.key",
        "C:\\proj\\.env",
        "C:\\proj\\secrets\\db.txt",
    ],
)
def test_blocks_secrets(path):
    r = call("Read", path)
    assert r.returncode == 2
    assert "機密檔案" in r.stderr


@pytest.mark.parametrize(
    "path", [".ENV", "Secrets/x", "A.PEM", ".Env.Production", "config/secrets"]
)
def test_case_insensitive(path):
    assert call("Read", path).returncode == 2


@pytest.mark.parametrize("tool", ["Read", "Edit", "Write"])
def test_env_example_allowed(tool):
    assert call(tool, "app/.env.example").returncode == 0


@pytest.mark.parametrize("tool", ["Edit", "Write", "MultiEdit"])
def test_lockfile_write_blocked(tool):
    r = call(tool, "uv.lock")
    assert r.returncode == 2
    assert "lockfile" in r.stderr or "uv.lock" in r.stderr


def test_lockfile_read_allowed():
    assert call("Read", "uv.lock").returncode == 0


@pytest.mark.parametrize(
    "path",
    [
        "app/main.py",
        "docs/secrets-handling.md",
        "environment.py",
        "key_utils.py",
        "src/env/settings.py",
    ],
)
def test_no_false_positive(path):
    r = call("Edit", path)
    assert r.returncode == 0, r.stderr


def test_grep_path():
    assert call("Grep", ".env", key="path").returncode == 2
    assert call("Grep", "src", key="path").returncode == 0


@pytest.mark.parametrize("payload", ["not json", "[]", '{"tool_input": "x"}'])
def test_malformed_fails_closed(payload):
    r = run_hook(HOOK, payload)
    assert r.returncode == 2
    assert "無法解析 hook 輸入" in r.stderr


def test_missing_path_allowed():
    assert run_hook(HOOK, {"tool_name": "Read", "tool_input": {}}).returncode == 0


def test_blocks_even_with_non_utf8_stdio():
    import os

    env = dict(os.environ, PYTHONIOENCODING="cp1252")
    r = run_hook(HOOK, {"tool_name": "Read", "tool_input": {"file_path": ".env"}}, env=env)
    assert r.returncode == 2, r.stderr
    assert "已阻擋" in r.stderr  # 訊息保持可讀
