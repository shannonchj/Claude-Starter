"""stack 的路徑範圍規則（rules/*.md）與 stack agent 的靜態檢查。"""

import re

import pytest
from conftest import REPO

RULES = sorted((REPO / "stacks").glob("*/rules/*.md"))
STACK_AGENTS = sorted((REPO / "stacks").glob("*/agents/*.md"))
WRITE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


def frontmatter_block(text):
    m = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    assert m, "缺少 frontmatter"
    return m.group(1)


def test_found_rules():
    assert len(RULES) >= 3


@pytest.mark.parametrize("path", RULES, ids=lambda p: p.relative_to(REPO).as_posix())
def test_rule_has_paths(path):
    block = frontmatter_block(path.read_text(encoding="utf-8"))
    assert block.startswith("paths:"), block
    globs = re.findall(r'^\s+-\s+"([^"]+)"$', block, re.MULTILINE)
    assert globs, block


@pytest.mark.parametrize("path", RULES, ids=lambda p: p.relative_to(REPO).as_posix())
def test_rule_paths_mentioned_in_stack_md(path):
    stack_md = (path.parents[1] / "CLAUDE.stack.md").read_text(encoding="utf-8")
    assert f"`{path.name}`" in stack_md, path.name


@pytest.mark.parametrize("path", STACK_AGENTS, ids=lambda p: p.relative_to(REPO).as_posix())
def test_stack_agent_read_only(path):
    block = frontmatter_block(path.read_text(encoding="utf-8"))
    fields = dict(line.split(":", 1) for line in block.splitlines() if ":" in line)
    assert fields["name"].strip() == path.stem
    assert fields["description"].strip()
    tools = {t.strip() for t in fields["tools"].split(",")}
    assert not tools & WRITE_TOOLS


def test_migration_reviewer_referenced():
    stack_md = (REPO / "stacks" / "python-fastapi" / "CLAUDE.stack.md").read_text(encoding="utf-8")
    guide = (REPO / "core" / "docs" / "agents" / "delegation-guidelines.md").read_text(
        encoding="utf-8"
    )
    assert "migration-reviewer" in stack_md
    assert "migration-reviewer" in guide


# ---- 權限：會改檔或寫 DB 的指令不在 allow（stack-hook-and-permissions）----

FASTAPI = REPO / "stacks" / "python-fastapi"


def _fastapi_permissions():
    import json

    return json.loads((FASTAPI / "settings.stack.json").read_text(encoding="utf-8"))["permissions"]


def test_stack_allow_has_no_write_commands():
    perms = _fastapi_permissions()
    allow, ask = perms["allow"], perms["ask"]
    assert not [r for r in allow if r.startswith("Bash(uv run alembic upgrade")]
    assert "Bash(uv run ruff:*)" not in allow
    # 權限順序是 deny → ask → allow，與規則具體程度無關：allow 中的 ruff 只能是精確的檢查指令
    ruff_allow = [r for r in allow if r.startswith("Bash(uv run ruff")]
    assert ruff_allow == [
        "Bash(uv run ruff format --check app tests)",
        "Bash(uv run ruff check app tests)",
    ]
    assert not [r for r in ruff_allow if "*" in r or "--fix" in r]
    assert "Bash(uv run alembic upgrade:*)" in ask
    assert "Bash(uv run ruff check --fix:*)" in ask


def test_ask_does_not_cover_quality_gate_checks():
    """ask 優先於 allow：任何 ask 規則都不能蓋到 Quality Gate 的檢查指令，否則每次都會詢問。"""
    ask = _fastapi_permissions()["ask"]
    for command in ("uv run ruff format --check app tests", "uv run ruff check app tests"):
        for rule in ask:
            pattern = rule[len("Bash(") : -1]
            prefix = pattern.removesuffix(":*")
            matched = command.startswith(prefix) if pattern.endswith(":*") else command == prefix
            assert not matched, (rule, command)


def test_ruff_allow_matches_quality_gate():
    """allow 的精確指令必須與 CLAUDE.stack.md 的 Quality Gate 完全一致。"""
    stack_md = (FASTAPI / "CLAUDE.stack.md").read_text(encoding="utf-8")
    for rule in _fastapi_permissions()["allow"]:
        if rule.startswith("Bash(uv run ruff"):
            assert f"`{rule[len('Bash(') : -1]}`" in stack_md, rule
