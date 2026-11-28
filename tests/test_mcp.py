"""MCP 為可選 integration：Core 不預設啟用、不放寬 permission、範例不含 secret。"""

import json

from conftest import REPO, cli

MCP_DOCS = REPO / "core" / "docs" / "integrations" / "mcp"


def test_core_has_no_mcp_servers():
    assert json.loads((REPO / "core" / ".mcp.json").read_text(encoding="utf-8")) == {
        "mcpServers": {}
    }


def test_permissions_not_loosened():
    settings = json.loads((REPO / "core" / ".claude" / "settings.json").read_text(encoding="utf-8"))
    for stack in cli.available_stacks():
        path = REPO / "stacks" / stack / "settings.stack.json"
        if path.exists():
            settings = cli.merge_settings(settings, json.loads(path.read_text(encoding="utf-8")))
        assert not [r for r in settings["permissions"]["allow"] if r.startswith("mcp__")], stack


def read(name):
    path = MCP_DOCS / name
    return path.read_text(encoding="utf-8") if path.exists() else ""


def test_docs_exist_and_indexed():
    index = (REPO / "core" / "docs" / "README.md").read_text(encoding="utf-8")
    for name in ("overview.md", "security.md", "setup.md"):
        assert (MCP_DOCS / name).is_file(), name
        assert f"](integrations/mcp/{name})" in index, name


def test_security_topics():
    text = read("security.md")
    for topic in (
        "## 來源審查",
        "## Read-only 與 Write-capable",
        "## Secret",
        "## Prompt injection",
        "mcp__<server>__*",
        "## Database",
        "只連本地或開發環境",
    ):
        assert topic in text, topic


def test_setup_commands():
    text = read("setup.md")
    for item in (
        "claude mcp add",
        "claude mcp list",
        "claude mcp remove",
        "/mcp",
        "local",
        "project",
        "user",
    ):
        assert item in text, item


def test_security_model_links_mcp():
    text = (REPO / "core" / "docs" / "security" / "security-model.md").read_text(encoding="utf-8")
    assert "](../integrations/mcp/security.md)" in text
