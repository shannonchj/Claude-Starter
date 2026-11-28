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
