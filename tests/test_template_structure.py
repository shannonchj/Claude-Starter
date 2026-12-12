"""模板結構驗證：JSON 可解析、skill frontmatter、CLAUDE.base.md marker、docs 索引連結。"""

import json
import re

import pytest
from conftest import REPO, cli

JSON_FILES = sorted(
    [p for p in (REPO / "core").rglob("*.json")]
    + list((REPO / "stacks").glob("*/settings.stack.json"))
)
SKILL_DIRS = sorted(p for p in (REPO / "core").glob(".claude/skills/*") if p.is_dir()) + sorted(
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


SECURITY_DOCS = ["security-model.md", "permission-policy.md", "sandbox-policy.md"]


def test_security_docs_indexed():
    index = (REPO / "core" / "docs" / "README.md").read_text(encoding="utf-8")
    for name in SECURITY_DOCS:
        assert (REPO / "core" / "docs" / "security" / name).is_file(), name
        assert f"](security/{name})" in index, name


def test_security_layers_table():
    text = (REPO / "core" / "docs" / "security" / "security-model.md").read_text(encoding="utf-8")
    assert "不應單獨依賴" in text
    for layer in ("Instructions / Rules", "Tool Allowlist", "Permission", "Hook", "Sandbox", "CI"):
        assert f"| {layer} |" in text, layer


def test_hooks_readme_limitations():
    from hooks.test_block_dangerous_bash import KNOWN_GAPS

    text = (REPO / "core" / ".claude" / "hooks" / "README.md").read_text(encoding="utf-8")
    assert "heuristic guard，不是 sandbox" in text
    for gap in KNOWN_GAPS:
        assert f"`{gap}`" in text, gap


def test_sandbox_example_is_valid_json():
    text = (REPO / "core" / "docs" / "security" / "sandbox-policy.md").read_text(encoding="utf-8")
    block = re.search(r"```json\n(.*?)```", text, re.DOTALL).group(1)
    assert json.loads(block)["sandbox"]["enabled"] is True


HOOKS_README = REPO / "core" / ".claude" / "hooks" / "README.md"
LAUNCHER = 'sh "$CLAUDE_PROJECT_DIR"/.claude/hooks/run_hook.sh '
SETTINGS_FILES = [
    REPO / "core" / ".claude" / "settings.json",
    *sorted((REPO / "stacks").glob("*/settings.stack.json")),
]


@pytest.mark.parametrize("path", SETTINGS_FILES, ids=lambda p: p.parent.name)
def test_hook_commands_use_launcher(path):
    settings = json.loads(path.read_text(encoding="utf-8"))
    for event, entries in settings.get("hooks", {}).items():
        mode = "guard" if event == "PreToolUse" else "soft"
        for entry in entries:
            for h in entry["hooks"]:
                assert h["command"].startswith(f"{LAUNCHER}{mode} "), (event, h["command"])
                assert "python" not in h["command"]


def test_launcher_docs():
    text = HOOKS_README.read_text(encoding="utf-8")
    section = text.split("## 啟動器：run_hook.sh", 1)[1].split("\n## ", 1)[0]
    for item in (
        "guard",
        "soft",
        "CLAUDE_STARTER_PYTHON",
        "### 舊專案升級",
        ".gitattributes",
        "exit 127",
    ):
        assert item in section, item
    assert "Windows 上把 `python3` 改成 `python`" not in text


LOCAL_EXAMPLE = REPO / "core" / ".claude" / "settings.local.json.example"


def _optional_hooks_example():
    return json.loads(LOCAL_EXAMPLE.read_text(encoding="utf-8"))


def test_optional_hooks_example():
    hooks = _optional_hooks_example()["hooks"]
    assert set(hooks) == {"SessionStart", "Notification"}
    for entries in hooks.values():
        for entry in entries:
            for h in entry["hooks"]:
                assert h["command"].startswith(LAUNCHER + "soft "), h["command"]
                script = h["command"].rsplit(" ", 1)[1]
                assert (REPO / "core" / ".claude" / "hooks" / script).is_file(), script


def test_optional_hooks_docs():
    text = HOOKS_README.read_text(encoding="utf-8").split("## 可選 hooks", 1)[1]
    for item in (
        ".claude/settings.local.json",
        "disableAllHooks",
        "Windows 不支援通知",
        "通知不含任務內容",
        "--with-notify",
        "--with-session-start",
        "預設不複製",
    ):
        assert item in text, item


def test_root_docs_index_links_resolve():
    path = REPO / "docs" / "README.md"
    links = [link for link in LINK.findall(path.read_text(encoding="utf-8")) if "://" not in link]
    assert len(links) >= 8
    missing = [link for link in links if not (path.parent / link).exists()]
    assert not missing, missing


# Claude Code 內建 / bundled 指令名稱（code.claude.com/docs/en/commands、/skills，2026-11-29 查證）。
# ship / ship-local / steward 的自訂版本一律不載入；其他同名者的 alias 仍指向內建，行為不可靠。
BUILTIN_NAMES = {
    "ship",
    "ship-local",
    "steward",
    "review",
    "code-review",
    "plan",
    "verify",
    "init",
    "security-review",
    "simplify",
}


def test_skill_names_do_not_shadow_builtins():
    clashes = [p.relative_to(REPO).as_posix() for p in SKILL_DIRS if p.name in BUILTIN_NAMES]
    assert not clashes, clashes


# ---- 測試步驟不可請 Claude 實際執行危險指令（skills-and-docs）----

ASK_CLAUDE_FORCE_PUSH = re.compile(r"請 Claude 執行 `([^`]*git push[^`]*(?:--force|\s-f\b)[^`]*)`")


def test_no_real_force_push_in_test_steps():
    """hook 失效（正是要測的情況）時會真的 force push；只能用 --dry-run 或手動餵 JSON。"""
    docs = sorted((REPO / "core").rglob("*.md")) + sorted((REPO / "docs" / "testing").rglob("*.md"))
    offenders = [
        f"{p.relative_to(REPO).as_posix()}: {cmd}"
        for p in docs
        for cmd in ASK_CLAUDE_FORCE_PUSH.findall(p.read_text(encoding="utf-8"))
        if "--dry-run" not in cmd
    ]
    assert not offenders, offenders
