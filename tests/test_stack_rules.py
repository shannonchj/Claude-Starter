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
