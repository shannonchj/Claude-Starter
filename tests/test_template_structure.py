"""模板結構驗證：JSON 可解析、skill frontmatter、CLAUDE.base.md marker、docs 索引連結。"""
import json
import re

import pytest

from conftest import REPO, cli

JSON_FILES = sorted(
    [p for p in (REPO / "core").rglob("*.json")] + list((REPO / "stacks").glob("*/settings.stack.json"))
)
SKILL_DIRS = sorted(p for p in REPO.glob("*/.claude/skills/*") if p.is_dir()) + sorted(
    p for p in REPO.glob("stacks/*/skills/*") if p.is_dir()
)


def frontmatter(text: str) -> dict:
    m = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    assert m, "缺少 frontmatter"
    fields = {}
    for line in m.group(1).splitlines():
        if ":" in line and not line.startswith(" "):
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip()
    return fields


@pytest.mark.parametrize("path", JSON_FILES, ids=lambda p: p.relative_to(REPO).as_posix())
def test_json_parses(path):
    json.loads(path.read_text(encoding="utf-8"))


def test_found_skills():
    assert len(SKILL_DIRS) >= 4


@pytest.mark.parametrize("skill_dir", SKILL_DIRS, ids=lambda p: p.relative_to(REPO).as_posix())
def test_skill_frontmatter(skill_dir):
    skill = skill_dir / "SKILL.md"
    assert skill.is_file()
    fields = frontmatter(skill.read_text(encoding="utf-8"))
    assert fields.get("name") == skill_dir.name
    assert fields.get("description")


def test_claude_base():
    text = (REPO / "core" / "CLAUDE.base.md").read_text(encoding="utf-8")
    assert text.splitlines().count(cli.MARKER) == 1
    assert len(text.splitlines()) <= 100


LINK = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")


@pytest.mark.parametrize("index", ["core/docs/README.md"])
def test_docs_index_links_resolve(index):
    path = REPO / index
    links = [l for l in LINK.findall(path.read_text(encoding="utf-8")) if "://" not in l]
    assert links
    missing = [l for l in links if not (path.parent / l).exists()]
    assert not missing, missing
