import re

from conftest import REPO, cli

M = cli.MARKER
BASE = (
    f"# CLAUDE.md\n\n## 環境與指令\n- 佔位\n\n## 目錄\n- 佔位目錄\n\n{M}\n\n## 核心規則\n- 規則\n"
)


def test_same_heading_replaced():
    out = cli.merge_claude_md(BASE, "## 環境與指令\n- uv sync\n")
    assert "- uv sync" in out
    assert "- 佔位\n" not in out
    assert "- 佔位目錄" in out
    assert "- 規則" in out


def test_new_section_at_marker():
    out = cli.merge_claude_md(BASE, "## 技術棧規則\n- stack rule\n")
    assert M not in out
    assert out.index("## 目錄") < out.index("## 技術棧規則") < out.index("## 核心規則")


def test_no_marker_appends():
    base = "# T\n\n## A\n- a\n"
    out = cli.merge_claude_md(base, "## New\n- n\n")
    assert out.endswith("## New\n- n\n")


def test_empty_stack():
    out = cli.merge_claude_md(BASE, "")
    expected = re.sub(r"\n{3,}", "\n\n", BASE.replace(M + "\n", "")).rstrip() + "\n"
    assert out == expected


def test_heading_inside_fence_ignored():
    stack = "## 技術棧規則\n範例：\n```md\n## not-heading\n```\n- 規則二\n"
    out = cli.merge_claude_md(BASE, stack)
    assert "```md\n## not-heading\n```\n- 規則二" in out
    assert out.count("## not-heading") == 1


def test_base_fence_heading_not_replaced():
    base = f"# T\n\n```md\n## 環境與指令\n```\n\n## 環境與指令\n- 佔位\n\n{M}\n"
    out = cli.merge_claude_md(base, "## 環境與指令\n- real\n")
    assert "```md\n## 環境與指令\n```" in out
    assert "- real" in out and "- 佔位" not in out


def test_multiple_markers():
    base = f"# T\n\n{M}\n\n## A\n- a\n\n{M}\n"
    out = cli.merge_claude_md(base, "## New\n- n\n")
    assert M not in out
    assert out.index("## New") < out.index("## A")
    assert out.count("## New") == 1


def test_duplicate_base_heading_first_only():
    base = "# T\n\n## X\n- first\n\n## X\n- second\n"
    out = cli.merge_claude_md(base, "## X\n- replaced\n")
    assert "- first" not in out
    assert "- second" in out


def test_trailing_newline_and_no_blank_runs():
    out = cli.merge_claude_md(BASE + "\n\n\n", "## 技術棧規則\n\n\n\n- x\n\n\n")
    assert out.endswith("\n") and not out.endswith("\n\n")
    assert "\n\n\n" not in out


def test_real_templates_output_unchanged():
    """真實模板的合併結果。刻意修改 CLAUDE.base.md / CLAUDE.stack.md 後執行
    `uv run python tests/fixtures/regen_golden.py` 重新產生，並在 diff 中確認變化符合預期。"""
    base = (REPO / "core" / "CLAUDE.base.md").read_text(encoding="utf-8")
    stack = (REPO / "stacks" / "python-fastapi" / "CLAUDE.stack.md").read_text(encoding="utf-8")
    golden = (REPO / "tests" / "fixtures" / "claude_md_python_fastapi.golden.md").read_text(
        encoding="utf-8"
    )
    assert cli.merge_claude_md(base, stack) == golden
