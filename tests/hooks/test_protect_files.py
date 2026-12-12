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


# ---- 涵蓋率擴充（secret-guard-coverage）----


@pytest.mark.parametrize(
    "path",
    [
        "/p/.envrc",
        "/p/prod.env",
        "/home/u/.netrc",
        "C:\\Users\\u\\_netrc",
        "/p/.npmrc",
        "/p/.pypirc",
        "/p/.git-credentials",
        "/p/terraform.tfvars",
        "/home/u/.kube/config",
        "/home/u/.docker/config.json",
        "/p/id_ecdsa",
        "/home/u/.ssh-backup/id_dsa",
    ],
)
def test_blocks_new_patterns(path):
    r = call("Read", path)
    assert r.returncode == 2, path
    assert "機密檔案" in r.stderr


@pytest.mark.parametrize(
    "path",
    [
        "/p/.env.example",
        "/p/environment.py",
        "/p/docs/env.md",
        "/p/kube/config.yaml",
        "/p/.kube/config.yaml",
        "/p/docker/config.json",
        "/p/app/settings.py",
    ],
)
def test_new_patterns_no_false_positive(path):
    assert call("Read", path).returncode == 0, path


def grep(glob, path="."):
    payload = {"tool_name": "Grep", "tool_input": {"pattern": "KEY", "path": path, "glob": glob}}
    return run_hook(HOOK, payload)


@pytest.mark.parametrize(
    "glob",
    [
        ".env*",
        "*.pem",
        "**/.env",
        "secrets/*",
        "*.{env,py}",
        "{.npmrc,x}",
        ".ENV*",
        "[.]env",
        "*.tf?ars",
        "*.{pem",
    ],
)
def test_grep_glob_targeting_secrets_blocked(glob):
    r = grep(glob)
    assert r.returncode == 2, glob
    assert "機密檔案" in r.stderr


@pytest.mark.parametrize("glob", ["*", "*.*", "**/*.py", "src/**", "*.{py,ts}", "*.md", "**/*"])
def test_grep_ordinary_glob_allowed(glob):
    assert grep(glob).returncode == 0, glob


def test_glob_tool_not_checked_by_project_hook():
    """Glob 工具只列檔名、不讀內容；專案層不攔（全域層會攔）。"""
    r = run_hook(HOOK, {"tool_name": "Glob", "tool_input": {"pattern": ".env*"}})
    assert r.returncode == 0


def test_notebook_path_checked():
    r = call("NotebookEdit", "/p/.env", key="notebook_path")
    assert r.returncode == 2
    assert call("NotebookEdit", "/p/a.ipynb", key="notebook_path").returncode == 0


def bash(command):
    return run_hook(HOOK, {"tool_name": "Bash", "tool_input": {"command": command}})


@pytest.mark.parametrize(
    "command",
    [
        "cat .env",
        "cp ~/.ssh/id_rsa /tmp/x",
        "cat config/secrets/db.yml",
        "head -n 3 prod.env",
        "cat ~/.netrc",
        "docker compose --env-file=.env up",
        "type C:\\proj\\.env",
    ],
)
def test_bash_secret_blocked(command):
    r = bash(command)
    assert r.returncode == 2, command
    assert "指令中出現機密路徑" in r.stderr


@pytest.mark.parametrize(
    "command",
    ["cat .env.example", 'git commit -m "rotate secrets"', "git status", "ls -la", "uv run pytest"],
)
def test_bash_ordinary_allowed(command):
    assert bash(command).returncode == 0, command


@pytest.mark.parametrize("command", [None, 1, ["cat", "x"]])
def test_bash_non_string_command_fails_closed(command):
    r = run_hook(HOOK, {"tool_name": "Bash", "tool_input": {"command": command}})
    assert r.returncode == 2
