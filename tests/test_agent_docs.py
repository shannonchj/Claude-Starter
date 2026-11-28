"""core/docs/agents/：subagent task contract 與 delegation rules。"""

from conftest import REPO

DOCS = REPO / "core" / "docs" / "agents"
AGENT_NAMES = sorted(p.stem for p in (REPO / "core" / ".claude" / "agents").glob("*.md"))


def read(name):
    path = DOCS / name
    return path.read_text(encoding="utf-8") if path.exists() else ""


def test_task_contract_fields():
    text = read("agent-task-contract.md")
    for field in (
        "Objective",
        "Scope",
        "Context / References",
        "Constraints",
        "Allowed Tools",
        "Expected Output",
        "Completion Criteria",
    ):
        assert f"| {field} |" in text, field


def test_report_common_fields():
    text = read("agent-task-contract.md")
    for field in ("Evidence", "Files", "Risks", "Uncertainties"):
        assert f"| {field} |" in text, field


def test_compat_table_covers_all_agents():
    text = read("agent-task-contract.md")
    assert len(AGENT_NAMES) == 6
    for name in AGENT_NAMES:
        assert f"| {name} |" in text, name
