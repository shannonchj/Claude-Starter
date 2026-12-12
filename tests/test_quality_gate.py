"""使用者專案的 Quality Gate 介面：Core 只放佔位，Stack 以同名段落提供指令。"""

import re

import pytest
from conftest import REPO, cli

BASE = (REPO / "core" / "CLAUDE.base.md").read_text(encoding="utf-8")
ITEMS = ["Format check", "Lint", "Lint 自動修正", "型別", "單元測試", "整合測試", "完整驗證"]
BLOCKED_RULE = "缺少工具或指令仍是佔位時回報 BLOCKED，不可略過或視為通過"
PY_COMMANDS = re.compile(r"uv run|\bruff\b|\bmypy\b|\bpytest\b")


def section(text, heading):
    for h, body in cli.split_sections(text):
        if h == f"## {heading}":
            return "\n".join(body)
    raise AssertionError(f"找不到段落 ## {heading}")


def item_lines(body):
    return {
        m.group(1): m.group(2) for m in re.finditer(r"^- ([^：\n]+)：(.*)$", body, re.MULTILINE)
    }


def generated(stack="python-fastapi"):
    stack_md = (REPO / "stacks" / stack / "CLAUDE.stack.md").read_text(encoding="utf-8")
    return cli.merge_claude_md(BASE, stack_md)


def test_base_has_placeholders():
    items = item_lines(section(BASE, "Quality Gate"))
    for item in ITEMS:
        assert item in items, item
        assert "<" in items[item], item
    env = item_lines(section(BASE, "環境與指令"))
    for removed in ("測試", "Lint", "型別"):
        assert removed not in env, removed


def test_stack_template_matches_base():
    text = (REPO / "stacks" / "_template" / "CLAUDE.stack.md").read_text(encoding="utf-8")
    assert list(item_lines(section(text, "Quality Gate"))) == ITEMS
    env = item_lines(section(text, "環境與指令"))
    for removed in ("測試", "Lint", "型別"):
        assert removed not in env, removed


def test_missing_tool_rule():
    assert BLOCKED_RULE in section(BASE, "工作方式")
    assert BLOCKED_RULE in generated()


CORE_INSTRUCTION_FILES = [REPO / "core" / "CLAUDE.base.md"] + sorted(
    p
    for p in (REPO / "core" / ".claude").rglob("*.md")
    if "skills" in p.parts or "agents" in p.parts
)


@pytest.mark.parametrize(
    "path", CORE_INSTRUCTION_FILES, ids=lambda p: p.relative_to(REPO).as_posix()
)
def test_core_has_no_python_commands(path):
    hits = [
        line for line in path.read_text(encoding="utf-8").splitlines() if PY_COMMANDS.search(line)
    ]
    assert not hits, hits


REFERENCING = [
    "core/.claude/skills/review-changes/SKILL.md",
    "core/.claude/skills/ship-pr/SKILL.md",
    "core/.claude/agents/test-writer.md",
    "core/.claude/agents/verifier.md",
    "core/CLAUDE.base.md",
]


@pytest.mark.parametrize("rel", REFERENCING)
def test_references_use_quality_gate(rel):
    text = (REPO / rel).read_text(encoding="utf-8")
    assert "Quality Gate" in text
    assert "「環境與指令」中的" not in text


def py_gate():
    return item_lines(section(generated(), "Quality Gate"))


def test_python_fastapi_fills_all():
    items = py_gate()
    assert list(items) == ITEMS
    for item, value in items.items():
        assert "<" not in value, item
        assert "`" in value, item


def test_lint_separated_from_autofix():
    items = py_gate()
    assert "--fix" not in items["Lint"]
    assert "--fix" in items["Lint 自動修正"]
    others = {k: v for k, v in items.items() if k != "Lint 自動修正"}
    assert not [k for k, v in others.items() if "--fix" in v]


def test_full_verification_composition():
    full = py_gate()["完整驗證"]
    parts = ["ruff format --check", "ruff check app tests", "mypy", "pytest"]
    positions = [full.index(p) for p in parts]
    assert positions == sorted(positions)
    assert "--fix" not in full


def test_commands_allowed_by_stack_settings():
    import json

    settings = json.loads(
        (REPO / "stacks" / "python-fastapi" / "settings.stack.json").read_text(encoding="utf-8")
    )
    perms = settings["permissions"]
    tools = set(re.findall(r"uv run (\w+)", section(generated(), "Quality Gate")))
    assert tools == {"ruff", "mypy", "pytest"}

    def matches(rule, command):
        pattern = rule[len("Bash(") : -1]
        if pattern.endswith(":*"):
            return command.startswith(pattern.removesuffix(":*"))
        return command == pattern

    # 檢查類指令（不含自動修正）的每個子指令都免詢問：有 allow 涵蓋，且沒有 ask 蓋到（ask 優先於 allow）
    for item, value in py_gate().items():
        if "--fix" in value:
            continue
        for code in re.findall(r"`([^`]*uv run [^`]*)`", value):
            for command in (c.strip() for c in code.split("&&")):
                assert any(matches(r, command) for r in perms["allow"]), (item, command)
                assert not any(matches(r, command) for r in perms.get("ask", [])), (item, command)


def test_python_fastapi_env_section_has_no_check_commands():
    env = item_lines(section(generated(), "環境與指令"))
    for removed in ("測試", "Lint", "型別"):
        assert removed not in env, removed


def test_ruff_targets_project_dirs_not_template_files():
    """ruff 若掃 `.`，會依使用者專案的設定檢查 / 改寫模板的 .claude/hooks 與 .github/scripts。"""
    for item, value in py_gate().items():
        for cmd in re.findall(r"uv run ruff [^`&]*", value):
            assert not re.search(r"\s\.(\s|$)", cmd + " "), (item, cmd)
            assert "app" in cmd and "tests" in cmd, (item, cmd)
