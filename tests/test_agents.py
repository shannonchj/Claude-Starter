"""agent 定義的靜態 contract 檢查。"""

import re

from conftest import REPO

AGENTS = REPO / "core" / ".claude" / "agents"
WRITE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


def frontmatter(text):
    body = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL).group(1)
    return dict(line.split(":", 1) for line in body.splitlines() if ":" in line)


def tools_of(name):
    fields = frontmatter((AGENTS / f"{name}.md").read_text(encoding="utf-8"))
    return {t.strip() for t in fields["tools"].split(",")}


VERIFIER = (
    (AGENTS / "verifier.md").read_text(encoding="utf-8")
    if (AGENTS / "verifier.md").exists()
    else ""
)


def test_verifier_read_only_tools():
    fields = frontmatter(VERIFIER)
    assert fields["name"].strip() == "verifier"
    assert not tools_of("verifier") & WRITE_TOOLS


def test_verifier_output_contract():
    for heading in (
        "## Verification Summary",
        "## Commands Executed",
        "## Acceptance Criteria",
        "## Failures",
        "## Not Verified",
        "## Risks",
    ):
        assert heading in VERIFIER, heading


def test_verifier_status_rules():
    assert "Status: PASS / FAIL / BLOCKED / NOT RUN" in VERIFIER
    assert "沒有 exit code 0 的執行證據不可標 PASS" in VERIFIER


def test_verifier_restrictions():
    for rule in ("不可修改任何檔案", "不可執行「Lint 自動修正」", "不可執行外部寫入操作"):
        assert rule in VERIFIER, rule


def test_verifier_uses_quality_gate():
    assert "Quality Gate" in VERIFIER


def test_read_only_agents_have_no_write_tools():
    for name in ("code-reviewer", "researcher", "verifier"):
        assert not tools_of(name) & WRITE_TOOLS, name


def test_workflow_uses_verifier():
    review = (REPO / "core" / ".claude" / "skills" / "review" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    base = (REPO / "core" / "CLAUDE.base.md").read_text(encoding="utf-8")
    assert "**verifier**" in review
    assert "Status 非 PASS 時，審查結果不可標為「通過」" in review
    assert "交給 verifier subagent 執行 Quality Gate" in base
