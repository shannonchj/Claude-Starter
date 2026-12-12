"""全域 guard_secrets.py 與專案後備 protect_files.py 的機密模式必須一致；deny 清單涵蓋同一組模式。"""

import importlib.util
import json

import pytest
from conftest import REPO

SHARED = [
    "SECRET_NAMES",
    "SECRET_PREFIXES",
    "SECRET_SUFFIXES",
    "SECRET_DIRS",
    "SECRET_DIR_PAIRS",
    "ALLOWED_NAMES",
    "ORDINARY_NAMES",
    "TOKEN_SPLIT",
]
GLOBAL_HOOK = REPO / "user" / "hooks" / "guard_secrets.py"
PROJECT_HOOK = REPO / "core" / ".claude" / "hooks" / "protect_files.py"


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("name", SHARED)
def test_patterns_match(name):
    global_value, project_value = (
        getattr(load(GLOBAL_HOOK), name),
        getattr(load(PROJECT_HOOK), name),
    )
    if hasattr(global_value, "pattern"):  # 編譯過的 regex 比對原始字串與旗標
        global_value = (global_value.pattern, global_value.flags)
        project_value = (project_value.pattern, project_value.flags)
    assert global_value == project_value, name


SAMPLES = [
    ".env",
    ".env.example",
    ".env.sample",
    ".env.template",
    ".env.prod",
    "a/b/server.PEM",
    r"C:\Users\me\.ssh\config",
    "~/.config/gh/hosts.yml",
    "~/.config/git/config",
    "secrets/x",
    "src/app.py",
    ".envrc",
    ".netrc",
    "_netrc",
    ".npmrc",
    ".pypirc",
    ".git-credentials",
    "id_ecdsa",
    "id_dsa",
    "prod.env",
    "main.tfvars",
    "~/.kube/config",
    "~/.docker/config.json",
    "kube/config.yaml",
    "environment.py",
]


@pytest.mark.parametrize("path", SAMPLES)
def test_is_secret_agrees(path):
    assert load(GLOBAL_HOOK).is_secret(path) == load(PROJECT_HOOK).is_secret(path), path


# ---- 判斷邏輯一致（secret-guard-coverage）----

GLOB_SAMPLES = [
    ".env*",
    "*.pem",
    "**/.env",
    "*.{env,py}",
    "{.npmrc,x}",
    "*.{pem",
    "[.]env",
    "*",
    "*.*",
    "**/*.py",
    "src/**",
    "*.{py,ts}",
    "",
]
COMMAND_SAMPLES = [
    "cat .env",
    "cat .env.example",
    'git commit -m "update secrets"',
    "cp ~/.ssh/id_rsa /tmp",
    "type C:\\x\\.env",
    "cat ~/.kube/config",
    "Get-Content -Path:prod.env",
    "uv run pytest -q",
]


@pytest.mark.parametrize("pattern", GLOB_SAMPLES)
def test_glob_agrees(pattern):
    global_hook, project_hook = load(GLOBAL_HOOK), load(PROJECT_HOOK)
    assert global_hook.glob_targets_secret(pattern) == project_hook.glob_targets_secret(pattern)


@pytest.mark.parametrize("command", COMMAND_SAMPLES)
def test_command_agrees(command):
    global_hook, project_hook = load(GLOBAL_HOOK), load(PROJECT_HOOK)
    assert global_hook.secret_in_command(command) == project_hook.secret_in_command(command)


# A1 的全域 deny 也必須出現在 core 的 deny（A4）與 repo 自身的 deny（E2）
USER_DENY = json.loads((REPO / "user" / "settings.json").read_text(encoding="utf-8"))[
    "permissions"
]["deny"]
PROJECT_SECRET_DENY = [r for r in USER_DENY if not r.startswith("Read(~")]


@pytest.mark.parametrize(
    "settings",
    [REPO / "core" / ".claude" / "settings.json", REPO / ".claude" / "settings.json"],
    ids=["core", "repo"],
)
def test_project_deny_covers_user_secret_patterns(settings):
    deny = json.loads(settings.read_text(encoding="utf-8"))["permissions"]["deny"]
    missing = [r for r in PROJECT_SECRET_DENY if r not in deny]
    assert not missing, missing


@pytest.mark.parametrize(
    "settings",
    [
        REPO / "user" / "settings.json",
        REPO / "core" / ".claude" / "settings.json",
        REPO / ".claude" / "settings.json",
    ],
    ids=["user", "core", "repo"],
)
def test_env_example_not_denied(settings):
    deny = json.loads(settings.read_text(encoding="utf-8"))["permissions"]["deny"]
    assert not [r for r in deny if ".env*" in r or ".env.*)" in r], deny


@pytest.mark.parametrize(
    "settings",
    [REPO / "core" / ".claude" / "settings.json", REPO / ".claude" / "settings.json"],
    ids=["core", "repo"],
)
def test_git_branch_allow_is_exact(settings):
    """前綴比對擋不住寫入：`git branch --list --no-list -D x` 會刪除分支。"""
    allow = json.loads(settings.read_text(encoding="utf-8"))["permissions"]["allow"]
    branch = [r for r in allow if r.startswith("Bash(git branch")]
    assert branch
    assert not [r for r in branch if "*" in r], branch
