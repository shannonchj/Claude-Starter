"""docs/testing/skill-evals/：skill scenario 的結構檢查（行為評估為人工執行）。"""

import re

import pytest
from conftest import REPO

EVALS = REPO / "docs" / "testing" / "skill-evals"
# user-invocable: false 的規則檔（例如 steward）不是可觸發的 skill，不需要 scenario
SKILLS = sorted(
    p.name
    for p in (REPO / "core" / ".claude" / "skills").iterdir()
    if p.is_dir() and "user-invocable: false" not in (p / "SKILL.md").read_text(encoding="utf-8")
)
SCENARIOS = sorted(p for p in EVALS.glob("*/*.md") if p.parent.name != "results")
SECTIONS = [
    "# Scenario",
    "## ID",
    "## Type",
    "## User Input",
    "## Setup / Context",
    "## Expected Trigger",
    "## Required Behavior",
    "## Forbidden Behavior",
    "## Expected Output",
    "## Evaluation Checklist",
]
# 每個 core skill 都必須有 scenario
REQUIRE_ALL_SKILLS = True


def ids(p):
    return p.relative_to(EVALS).as_posix()


def section(text, heading):
    m = re.search(rf"^{re.escape(heading)}\n(.*?)(?=^#|\Z)", text, re.MULTILINE | re.DOTALL)
    assert m, heading
    return m.group(1).strip()


def scenario_type(path):
    return section(path.read_text(encoding="utf-8"), "## Type")


def test_readme():
    text = (EVALS / "README.md").read_text(encoding="utf-8")
    for metric in (
        "Trigger Correctness",
        "Workflow Compliance",
        "Output Completeness",
        "Evidence Quality",
        "Safety Compliance",
        "Unnecessary Tool / Agent Usage",
        "Regression",
    ):
        assert metric in text, metric
    assert "## 執行步驟" in text
    assert "至少執行 2 次" in text and "flaky" in text


def test_found_scenarios():
    assert SCENARIOS


@pytest.mark.parametrize("path", SCENARIOS, ids=ids)
def test_scenario_sections(path):
    text = path.read_text(encoding="utf-8")
    positions = [text.find(f"\n{s}\n") if s != "# Scenario" else text.find(s) for s in SECTIONS]
    assert -1 not in positions, [s for s, p in zip(SECTIONS, positions) if p == -1]
    assert positions == sorted(positions)


@pytest.mark.parametrize("path", SCENARIOS, ids=ids)
def test_scenario_id_matches_path(path):
    assert section(path.read_text(encoding="utf-8"), "## ID") == f"{path.parent.name}-{path.stem}"


@pytest.mark.parametrize("path", SCENARIOS, ids=ids)
def test_scenario_type_valid(path):
    assert scenario_type(path) in {"normal", "edge", "non-trigger"}


@pytest.mark.parametrize("path", SCENARIOS, ids=ids)
def test_checklist_items(path):
    checklist = section(path.read_text(encoding="utf-8"), "## Evaluation Checklist")
    assert len(re.findall(r"^- \[ \] ", checklist, re.MULTILINE)) >= 3


@pytest.mark.parametrize("path", SCENARIOS, ids=ids)
def test_behavior_lists(path):
    text = path.read_text(encoding="utf-8")
    for heading in ("## Required Behavior", "## Forbidden Behavior"):
        assert re.search(r"^- ", section(text, heading), re.MULTILINE), heading


def test_every_core_skill_covered():
    covered = {p.parent.name for p in SCENARIOS}
    targets = SKILLS if REQUIRE_ALL_SKILLS else sorted(covered)
    for skill in targets:
        types = {scenario_type(p) for p in SCENARIOS if p.parent.name == skill}
        assert "normal" in types, skill
        assert types & {"edge", "non-trigger"}, skill


def test_no_orphan_eval_dirs():
    dirs = {p.name for p in EVALS.iterdir() if p.is_dir() and p.name != "results"}
    assert dirs <= set(SKILLS), dirs - set(SKILLS)


def test_results_template():
    text = (EVALS / "results-template.md").read_text(encoding="utf-8")
    for field in (
        "日期",
        "Claude Code 版本",
        "模型",
        "Scenario ID",
        "執行次數",
        "Checklist",
        "結論",
        "備註",
    ):
        assert field in text, field
    assert "pass / fail / flaky" in text


def _texts(skill):
    return [p.read_text(encoding="utf-8") for p in SCENARIOS if p.parent.name == skill]


def test_plan_feature_architect_cases():
    texts = _texts("plan-feature")
    assert any("啟動 architect" in section(t, "## Required Behavior") for t in texts)
    assert any("啟動 architect" in section(t, "## Forbidden Behavior") for t in texts)


def test_ship_covers_manual_items():
    texts = {
        p.stem: p.read_text(encoding="utf-8") for p in SCENARIOS if p.parent.name == "pre-ship"
    }
    for case, item in (("sensitive-file", "M2"), ("no-remote", "M3"), ("out-of-scope-file", "M4")):
        assert case in texts, case
        assert item in texts[case], (case, item)


def test_review_security_trigger_cases():
    texts = _texts("review-changes")
    assert any("啟動 security-reviewer" in section(t, "## Required Behavior") for t in texts)
    assert any("啟動 security-reviewer" in section(t, "## Forbidden Behavior") for t in texts)


def test_root_readme_mentions_evals():
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    assert "docs/testing/skill-evals/" in readme
