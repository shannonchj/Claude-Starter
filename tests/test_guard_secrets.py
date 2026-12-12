"""全域 hook user/hooks/guard_secrets.py：放行、攔截、例外、Windows 路徑、Bash 讀取方式、fail-closed。"""

import pytest
from conftest import REPO, run_hook

HOOK = REPO / "user" / "hooks" / "guard_secrets.py"


def file_call(tool, path, key="file_path", args=()):
    return run_hook_args({"tool_name": tool, "tool_input": {key: path}}, args)


def shell_call(command, tool="Bash", args=()):
    return run_hook_args({"tool_name": tool, "tool_input": {"command": command}}, args)


def run_hook_args(payload, args):
    if not args:
        return run_hook(HOOK, payload)
    import json
    import subprocess
    import sys

    return subprocess.run(
        [sys.executable, "-X", "utf8", str(HOOK), *args],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )


FILE_TOOLS = ["Read", "Edit", "MultiEdit", "Write"]

BLOCKED_PATHS = [
    ".env",
    "app/.env",
    ".env.local",
    "config/.env.production",
    ".env.staging.local",
    "certs/server.pem",
    "tls.key",
    "keystore.p12",
    "~/.ssh/id_rsa",
    "~/.ssh/config",
    "/home/u/.aws/credentials",
    "~/.config/gh/hosts.yml",
    "secrets/db.txt",
    "credentials.json",
]

ALLOWED_PATHS = [
    "app/main.py",
    ".env.example",
    "app/.env.sample",
    ".env.template",
    "docs/environment.md",
    "src/keys.py",
    "public.pub",
    "~/.config/git/config",
    ".gitignore",
]

WINDOWS_PATHS = [
    r"C:\Users\me\.ssh\id_ed25519",
    r"C:\proj\.ENV",
    r"C:\proj\Config\.Env.Production",
    r"D:\Certs\SERVER.PEM",
    r"C:\Users\me\.AWS\credentials",
    r"C:\Users\me\.config\GH\hosts.yml",
    r"C:\proj\Secrets\token.txt",
]


@pytest.mark.parametrize("tool", FILE_TOOLS)
@pytest.mark.parametrize("path", BLOCKED_PATHS)
def test_file_tools_block_secrets(tool, path):
    r = file_call(tool, path)
    assert r.returncode == 2, r.stderr
    assert "已阻擋" in r.stderr


@pytest.mark.parametrize("tool", FILE_TOOLS)
@pytest.mark.parametrize("path", ALLOWED_PATHS)
def test_file_tools_allow_normal(tool, path):
    assert file_call(tool, path).returncode == 0


@pytest.mark.parametrize("path", WINDOWS_PATHS)
def test_windows_paths_case_insensitive(path):
    assert file_call("Read", path).returncode == 2


@pytest.mark.parametrize(
    "tool,key,value,code",
    [
        ("Grep", "path", "secrets", 2),
        ("Grep", "path", "src", 0),
        ("Grep", "glob", "*.pem", 2),
        # Grep 的 pattern 是搜尋文字，不是路徑；Glob 的 pattern 才是路徑
        ("Grep", "pattern", "secrets", 0),
        ("Grep", "pattern", "api.key", 0),
        ("Glob", "pattern", "secrets/*", 2),
        ("Glob", "pattern", "**/.env", 2),
        ("Glob", "pattern", "**/*.py", 0),
        ("Glob", "path", "~/.ssh", 2),
        ("NotebookEdit", "notebook_path", "secrets/a.ipynb", 2),
    ],
)
def test_search_tools(tool, key, value, code):
    assert file_call(tool, value, key=key).returncode == code


def test_grep_still_checks_path_when_pattern_given():
    payload = {"tool_name": "Grep", "tool_input": {"pattern": "TOKEN", "path": ".env"}}
    assert run_hook(HOOK, payload).returncode == 2


BLOCKED_COMMANDS = [
    "cat .env",
    "cat ./app/.env.local",
    "type .env",
    "type C:\\proj\\.env",
    "Get-Content .env",
    "Get-Content -Path:.env.production",
    "head -n 5 .env",
    "tail .env",
    "less ~/.ssh/id_rsa",
    "more secrets/token.txt",
    "copy .env backup.txt",
    "cp ~/.aws/credentials /tmp/x",
    "python -c \"print(open('.env').read())\"",
    "node -e \"require('fs').readFileSync('.env')\"",
    "grep TOKEN .env",
    "cat $HOME/.ssh/id_ed25519",
    "cat ~/.config/gh/hosts.yml",
    "ls ~/.ssh/",
    "openssl x509 -in server.pem",
    "base64 < tls.key",
]

ALLOWED_COMMANDS = [
    "git status",
    "ls -la",
    "cat README.md",
    "cp .env.example docs/env-sample.txt",
    "cat .env.example",
    "Get-Content .env.sample",
    "git commit -m 'remove secrets from config'",
    "uv run pytest -q",
    "echo process.env.API_URL",
]


@pytest.mark.parametrize("command", BLOCKED_COMMANDS)
@pytest.mark.parametrize("tool", ["Bash", "PowerShell"])
def test_shell_blocks_secret_paths(command, tool):
    r = shell_call(command, tool=tool)
    assert r.returncode == 2, (command, r.stderr)
    assert "機密路徑" in r.stderr


@pytest.mark.parametrize("command", ALLOWED_COMMANDS)
def test_shell_allows_normal(command):
    r = shell_call(command)
    assert r.returncode == 0, (command, r.stderr)


def test_deny_dir_option():
    args = ("--deny-dir", "sensitive")
    assert file_call("Read", "sensitive/people.csv", args=args).returncode == 2
    assert file_call("Read", r"C:\Data\Sensitive\x.csv", args=args).returncode == 2
    assert shell_call("cat sensitive/people.csv", args=args).returncode == 2
    assert shell_call("type .\\sensitive\\people.csv", tool="PowerShell", args=args).returncode == 2
    assert file_call("Read", "raw/people.csv", args=args).returncode == 0
    # 沒有指定時不攔
    assert file_call("Read", "sensitive/people.csv").returncode == 0


def test_bad_argument_fails_closed():
    assert file_call("Read", "a.py", args=("--nope",)).returncode == 2
    assert file_call("Read", "a.py", args=("--deny-dir",)).returncode == 2


@pytest.mark.parametrize(
    "payload",
    [
        "not json",
        "[]",
        '{"tool_name": "Read"}',
        '{"tool_name": "Bash", "tool_input": {"command": 1}}',
    ],
)
def test_malformed_input_fails_closed(payload):
    r = run_hook(HOOK, payload)
    assert r.returncode == 2
    assert "已阻擋" in r.stderr


def test_unknown_tool_without_paths_allowed():
    assert run_hook(HOOK, {"tool_name": "WebFetch", "tool_input": {"url": "x"}}).returncode == 0


# ---- 涵蓋率擴充（secret-guard-coverage）----


@pytest.mark.parametrize(
    "path", ["/p/.envrc", "/p/prod.env", "/home/u/.netrc", "/p/.npmrc", "/home/u/.kube/config"]
)
def test_blocks_new_patterns(path):
    assert file_call("Read", path).returncode == 2, path


@pytest.mark.parametrize(
    "tool, key, value",
    [
        ("Grep", "glob", ".env*"),
        ("Grep", "glob", "*.pem"),
        ("Grep", "glob", "*.{env,py}"),
        ("Glob", "pattern", ".env*"),
        ("Glob", "pattern", "**/*.tfvars"),
    ],
)
def test_glob_targeting_secrets_blocked(tool, key, value):
    r = file_call(tool, value, key=key)
    assert r.returncode == 2, value
    assert "機密" in r.stderr


@pytest.mark.parametrize(
    "tool, key, value",
    [
        ("Grep", "glob", "*"),
        ("Grep", "glob", "**/*.py"),
        ("Glob", "pattern", "**/*"),
        ("Glob", "pattern", "src/**/*.ts"),
        ("Grep", "pattern", ".env*"),  # Grep 的 pattern 是搜尋文字，不是路徑
    ],
)
def test_ordinary_glob_allowed(tool, key, value):
    assert file_call(tool, value, key=key).returncode == 0, value
