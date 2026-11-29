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


def test_delegation_rules():
    text = read("delegation-guidelines.md")
    for rule in (
        "只有可獨立完成、且結果可整合的任務才平行",
        "不讓多個 agent 同時修改相同檔案",
        "唯讀的研究與審查可以平行",
        "test-writer 與實作涉及同一檔案時，先分工或依序執行",
        "主對話負責整合與最終決策",
        "回報需包含 Evidence、Files、Risks、Uncertainties",
        "簡單任務不啟動多個 agent",
        "平行 agent 的數量與目的要在主對話中說明",
    ):
        assert rule in text, rule


def test_agent_selection_table():
    text = read("delegation-guidelines.md")
    for name in AGENT_NAMES:
        assert f"| {name} |" in text, name


def test_indexed():
    index = (REPO / "core" / "docs" / "README.md").read_text(encoding="utf-8")
    assert "| `agents/` |" in index
    for name in ("agent-task-contract.md", "delegation-guidelines.md"):
        assert f"](agents/{name})" in index, name


def test_claude_base_points_to_agent_docs():
    base = (REPO / "core" / "CLAUDE.base.md").read_text(encoding="utf-8")
    assert "委派 subagent 依 `docs/agents/`" in base
