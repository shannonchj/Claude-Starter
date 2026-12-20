"""stacks/*/scripts/check.sh 的機密內容掃描必須與 .claude/hooks/pre_commit_gate.py 的 SECRET_CONTENT 一致。

/ship-pr 在 commit 前跑 check.sh（CI 也跑），它是 push 前與 push 後檢查機密內容的共同入口。
假 token 一律在執行時組出來，避免本 repo 的 commit 關卡與 check.sh 掃到測試檔本身。
"""

import importlib.util
import re
import shutil
import subprocess

import pytest
from conftest import REPO

GATE = REPO / ".claude" / "hooks" / "pre_commit_gate.py"
CHECK_SCRIPTS = sorted(REPO.glob("stacks/*/scripts/check.sh"))
PATTERN = re.compile(r"^\s*-e '([^']+)' \\$", re.MULTILINE)
LEAD, TRAIL = "(^|[^A-Za-z0-9_])", "($|[^A-Za-z0-9_])"

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="需要 git")


def secret_content():
    spec = importlib.util.spec_from_file_location("pre_commit_gate", GATE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return [regex for regex, _ in module.SECRET_CONTENT]


def to_ere(pattern):
    """Python regex 的 \\b 改寫成 POSIX ERE 可用的前後字元類別；其他部分不變。"""
    if pattern.startswith(r"\b"):
        pattern = LEAD + pattern[2:]
    if pattern.endswith(r"\b"):
        pattern = pattern[:-2] + TRAIL
    assert r"\b" not in pattern, pattern
    return pattern


def scan_patterns(path):
    return PATTERN.findall(path.read_text(encoding="utf-8"))


def fake(kind):
    return {
        "key": "-----BEGIN RSA " + "PRIVATE KEY-----",
        "aws": "AKIA" + "ABCDEFGHIJKLMNOP",
        "ghp": "ghp_" + "a" * 36,
        "pat": "github_pat_" + "a" * 22,
        "slack": "xoxb-" + "1" * 10,
    }[kind]


def test_found_check_scripts():
    assert len(CHECK_SCRIPTS) >= 2


@pytest.mark.parametrize("path", CHECK_SCRIPTS, ids=lambda p: p.parent.parent.name)
def test_patterns_match_gate(path):
    assert scan_patterns(path) == [to_ere(r.pattern) for r in secret_content()]


@pytest.mark.parametrize("path", CHECK_SCRIPTS, ids=lambda p: p.parent.parent.name)
def test_scan_settings(path):
    text = path.read_text(encoding="utf-8")
    assert "git grep -lIE --untracked" in text
    for ext in ("example", "sample", "template"):
        assert f"':(exclude)*.{ext}'" in text, ext
    assert 'SECRET_SCAN_EXCLUDE=""' in text
    # 掃描在任何其他檢查之前
    later = [i for i in (text.find("uv run"), text.find("BLOCKED: scripts/check.sh")) if i != -1]
    assert later and text.index("git grep") < min(later)


SAMPLES = [
    ("key", True),
    ("aws", True),
    ("ghp", True),
    ("pat", True),
    ("slack", True),
]
NEGATIVE = [
    "token = 'xAKIA" + "ABCDEFGHIJKLMNOP'",  # 前面黏著字元
    "ghp_" + "a" * 35,  # 長度不足
    "xoxa-" + "1" * 10,
    "掃描 `PRIVATE KEY-----`、`AKIA` 開頭、`ghp_` 前綴",
]


def git_grep_hits(tmp_path, lines):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    for i, line in enumerate(lines):
        (tmp_path / f"f{i}.txt").write_text(line + "\n", encoding="utf-8")
    args = ["git", "grep", "-lIE", "--untracked"]
    for p in scan_patterns(CHECK_SCRIPTS[0]):
        args += ["-e", p]
    out = subprocess.run(
        args, cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", check=False
    )
    assert out.returncode in (0, 1), out.stderr
    return {int(name[1:-4]) for name in out.stdout.split()}


@needs_git
def test_git_grep_agrees_with_python(tmp_path):
    lines = [f"value = '{fake(kind)}'" for kind, _ in SAMPLES] + NEGATIVE
    python = {i for i, line in enumerate(lines) if any(r.search(line) for r in secret_content())}
    assert git_grep_hits(tmp_path, lines) == python
    assert python == set(range(len(SAMPLES)))


def run_check(tmp_path, stack, files):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "scripts").mkdir()
    shutil.copy(REPO / "stacks" / stack / "scripts" / "check.sh", tmp_path / "scripts")
    for name, content in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(content, encoding="utf-8")
    return subprocess.run(
        ["sh", "scripts/check.sh"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


@needs_git
@pytest.mark.parametrize("stack", ["python-fastapi", "_template"])
def test_untracked_token_fails(tmp_path, stack):
    out = run_check(tmp_path, stack, {"app/config.py": f"TOKEN = '{fake('ghp')}'\n"})
    assert out.returncode == 1
    assert "app/config.py" in out.stdout
    assert "疑似機密" in out.stderr
    # 只印檔名：機密不可出現在輸出（CI log、Stop hook 回饋給 Claude 的內容）
    assert fake("ghp") not in out.stdout + out.stderr


@needs_git
def test_clean_and_excluded_files_pass_scan(tmp_path):
    # _template 掃描通過後才會走到 BLOCKED 佔位
    out = run_check(
        tmp_path,
        "_template",
        {"app.py": "x = 1\n", ".env.example": f"TOKEN={fake('ghp')}\n", "a.sample": fake("aws")},
    )
    assert out.returncode == 1
    assert "疑似機密" not in out.stderr
    assert "BLOCKED: scripts/check.sh 尚未填寫" in out.stderr


@needs_git
def test_gitignored_file_not_scanned(tmp_path):
    out = run_check(
        tmp_path, "_template", {".gitignore": "local/\n", "local/x.txt": fake("slack") + "\n"}
    )
    assert "疑似機密" not in out.stderr


@needs_git
def test_not_git_repo_blocks(tmp_path):
    (tmp_path / "scripts").mkdir()
    shutil.copy(REPO / "stacks" / "_template" / "scripts" / "check.sh", tmp_path / "scripts")
    out = subprocess.run(
        ["sh", "scripts/check.sh"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        env={"PATH": "/usr/bin:/bin", "GIT_CEILING_DIRECTORIES": str(tmp_path.parent)},
    )
    assert out.returncode == 1
    assert "需要在 git repo 中執行" in out.stderr
