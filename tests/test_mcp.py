"""MCP 為可選 integration：Core 不預設啟用、不放寬 permission、範例不含 secret。"""

import json
import re

import pytest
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


INTEGRATIONS = ["documentation.md", "github-readonly.md", "postgres-readonly.md"]
SECTIONS = ["## 用途", "## 權限", "## 安裝", "## 設定", "## 風險", "## 驗證", "## 移除"]
EXAMPLES = sorted((MCP_DOCS / "examples").glob("*.json"))
SECRET = re.compile(r"ghp_|github_pat_|\bsk-|xox[bp]-|Bearer (?!\$\{)")


@pytest.mark.parametrize("name", INTEGRATIONS)
def test_integration_doc_sections(name):
    text = read(name)
    for section in SECTIONS:
        assert section in text, (name, section)


@pytest.mark.parametrize("name", INTEGRATIONS)
def test_access_level_label(name):
    first = read(name).splitlines()[2] if read(name) else ""
    assert "Read-only" in first or "Write-capable" in first, first


def test_examples_valid():
    assert [p.name for p in EXAMPLES] == ["documentation.json", "github-readonly.json"]
    for path in EXAMPLES:
        servers = json.loads(path.read_text(encoding="utf-8"))["mcpServers"]
        assert servers, path.name
        for name, server in servers.items():
            assert "type" in server, (path.name, name)


def test_examples_use_http():
    for path in EXAMPLES:
        for server in json.loads(path.read_text(encoding="utf-8"))["mcpServers"].values():
            if "url" in server:
                assert server["type"] == "http"


def test_examples_have_no_secrets():
    for path in EXAMPLES:
        assert not SECRET.search(path.read_text(encoding="utf-8")), path.name


def test_github_example_is_readonly():
    servers = json.loads(
        (MCP_DOCS / "examples" / "github-readonly.json").read_text(encoding="utf-8")
    )
    assert servers["mcpServers"]["github"]["url"].endswith("/readonly")


def test_postgres_requirements_only():
    assert not (MCP_DOCS / "examples" / "postgres-readonly.json").exists()
    text = read("postgres-readonly.md")
    for item in (
        "官方 reference server 已封存",
        "read-only 帳號",
        "僅本地 / 開發 DB",
        "不可提供 production credential",
    ):
        assert item in text, item


def test_overview_links_resolve():
    links = re.findall(r"\]\(([^)]+\.md)\)", read("overview.md"))
    assert links
    for link in links:
        assert (MCP_DOCS / link).is_file(), link
