"""Skill / 規則文件的靜態 contract 檢查（行為面另見 docs/testing/manual-verification.md）。"""

import json

import pytest
from conftest import REPO

SHIP = (REPO / "core" / ".claude" / "skills" / "ship-pr" / "SKILL.md").read_text(encoding="utf-8")
SHIP_RULE = "`/ship-pr` 是一次性授權：只涵蓋執行前列出的 commit、push、PR；超出範圍、deploy、production、資料庫變更仍需另外詢問"
BLANKET = ["git add .", "git add -A", "git add --all", "git commit -a"]


@pytest.mark.parametrize("pattern", BLANKET)
def test_ship_no_blanket_staging(pattern):
    offending = [
        l for l in SHIP.splitlines() if pattern in l and "不可" not in l and "禁止" not in l
    ]
    assert not offending, offending


def test_ship_explicit_path_staging():
    assert "git add -- <path>" in SHIP


def test_ship_required_steps_order():
    commit = SHIP.index("**Commit**")
    for anchor in ("**敏感檔案檢查**", "**列出授權範圍**", "git diff --cached"):
        assert SHIP.index(anchor) < commit, anchor
    scope = SHIP[SHIP.index("**列出授權範圍**") : commit]
    for item in ("branch", "remote", "檔案清單", "PR base"):
        assert item in scope, item


def test_ship_excluded_actions():
    for item in ("deploy", "production", "資料庫", "force push"):
        assert item in SHIP, item


def test_ship_rule_consistent():
    for rel in ("core/CLAUDE.base.md", "user/CLAUDE.md", "core/.claude/skills/ship-pr/SKILL.md"):
        assert SHIP_RULE in (REPO / rel).read_text(encoding="utf-8"), rel


def test_no_production_rule():
    text = (REPO / "core" / "CLAUDE.base.md").read_text(encoding="utf-8")
    assert "不讀取、不連接 production 憑證與資料庫" in text


def test_core_denies_blanket_staging():
    deny = json.loads((REPO / "core" / ".claude" / "settings.json").read_text(encoding="utf-8"))[
        "permissions"
    ]["deny"]
    for rule in (
        "Bash(git add -A)",
        "Bash(git add .)",
        "Bash(git add --all)",
        "Bash(git commit -a:*)",
        "Bash(git commit -am:*)",
    ):
        assert rule in deny, rule
