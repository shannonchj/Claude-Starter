"""core PR review workflow 與相關文件的字串檢查（不引入 YAML 依賴）。"""

from __future__ import annotations

import re
import sys

from conftest import REPO

CORE = REPO / "core"

WORKFLOW = (CORE / ".github" / "workflows" / "claude-code-review.yml").read_text(encoding="utf-8")
GUIDE = (CORE / "docs" / "guides" / "ai-coding-guidelines.md").read_text(encoding="utf-8")
REVIEW_MD = (CORE / "REVIEW.md").read_text(encoding="utf-8")


def test_push_debounce_only_on_synchronize():
    assert "PUSH_DEBOUNCE_SECONDS: 180" in WORKFLOW
    assert (
        "if: github.event.action == 'synchronize'\n"
        '        run: sleep "$PUSH_DEBOUNCE_SECONDS"' in WORKFLOW
    )
    assert "cancel-in-progress: true" in WORKFLOW


def test_plan_gets_base_sha_and_diff_uses_diff_base():
    assert '--base-sha "$BASE_SHA"' in WORKFLOW
    assert ".diff_base" in WORKFLOW
    assert 'git diff "$diff_base" "$HEAD_SHA" -- "$path"' in WORKFLOW


def test_shard_model_and_usage_fields():
    assert "format('--model {0}', matrix.model)" in WORKFLOW
    for field in (
        "input_tokens",
        "output_tokens",
        "cache_read_input_tokens",
        "cache_creation_input_tokens",
        "cost_usd",
    ):
        assert field in WORKFLOW


def test_shard_prompt_cross_file_and_generic():
    assert "`pr_files`" in WORKFLOW
    assert "e. cross-file:" in WORKFLOW
    assert 'base REVIEW.md "What Important means here"' in WORKFLOW
    assert not re.search(r"\bSDK\b|hw_tests|sdk-notes|Xsens", WORKFLOW, re.IGNORECASE)


def test_failed_round_not_counted():
    # 輪次只算 SUMMARY_MARKER；失敗輪用另一個標記
    assert 'SUMMARY_MARKER: "<!-- claude-review-summary -->"' in WORKFLOW
    assert "claude-review-failed" in WORKFLOW


def test_guide_describes_new_behaviour():
    section = GUIDE.split("### PR 自動 review", 1)[1].split("\n## ", 1)[0]
    for phrase in (
        "只給上一輪之後的 diff",
        "force-push、rebase",
        "併入相鄰分片",
        "Sonnet",
        "PUSH_DEBOUNCE_SECONDS",
        "`pr_files`",
        "不計入輪次",
        "已審的 X 個檔案中沒有發現問題",
    ):
        assert phrase in section, phrase


def test_review_md_skips_ci_checked_items():
    do_not_report = REVIEW_MD.split("## Do not report", 1)[1].split("\n## ", 1)[0]
    assert "CI 已用確定性檢查擋下的項目" in do_not_report


def test_guide_documents_setup_and_troubleshooting():
    section = GUIDE.split("### PR 自動 review", 1)[1].split("\n## ", 1)[0]
    for phrase in (
        "https://github.com/apps/claude",
        "/install-github-app",
        "claude setup-token",
        "Claude Code is not installed on this repository",
        "排錯",
    ):
        assert phrase in section, phrase


# ---- claude-starter 自己的 PR review（根目錄副本） ----

ROOT_WORKFLOW = (REPO / ".github" / "workflows" / "claude-code-review.yml").read_text(
    encoding="utf-8"
)
ROOT_REVIEW_MD = (REPO / "REVIEW.md").read_text(encoding="utf-8")


def test_core_workflow_uses_scripts_dir_variable():
    assert "  REVIEW_SCRIPTS: .github/scripts\n" in WORKFLOW
    assert 'python "base/${REVIEW_SCRIPTS}/review_plan.py"' in WORKFLOW
    assert 'python "base/${REVIEW_SCRIPTS}/review_summary.py"' in WORKFLOW
    assert 'python "${REVIEW_SCRIPTS}/' not in WORKFLOW
    assert "sparse-checkout: ${{ env.REVIEW_SCRIPTS }}" in WORKFLOW
    assert "python .github/scripts/" not in WORKFLOW


def test_root_workflow_in_sync_with_core():
    """根目錄副本只允許開頭註解與 REVIEW_SCRIPTS 不同。"""
    root = [line for line in ROOT_WORKFLOW.splitlines() if not line.startswith("#")]
    assert "  REVIEW_SCRIPTS: core/.github/scripts" in root
    root = [
        "  REVIEW_SCRIPTS: .github/scripts"
        if line == "  REVIEW_SCRIPTS: core/.github/scripts"
        else line
        for line in root
    ]
    assert root == WORKFLOW.splitlines()


def _plan_module():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "review_plan_root", CORE / ".github" / "scripts" / "review_plan.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclass 需要從 sys.modules 找到模組
    spec.loader.exec_module(module)
    return module


def test_root_review_scope_tiers():
    rp = _plan_module()
    rules = rp.parse_scope(ROOT_REVIEW_MD)
    assert rules[-1] == ("2", "*")
    expected = {
        "uv.lock": "exclude",
        "src/claude_starter/cli.py": "1",
        "init.py": "1",
        "scripts/verify.py": "1",
        "core/.claude/hooks/run_hook.sh": "1",
        "stacks/python-fastapi/hooks/ruff_format.py": "1",
        "core/.github/scripts/review_plan.py": "1",
        ".github/workflows/ci.yml": "1",
        "tests/ci/test_review_plan.py": "3",
        "core/docs/guides/ai-coding-guidelines.md": "4",
        "docs/specs/x.md": "4",
        "core/.claude/skills/review-changes/SKILL.md": "2",
        "core/REVIEW.md": "2",
        "stacks/python-fastapi/settings.stack.json": "2",
        "README.md": "4",
        "pyproject.toml": "2",
    }
    for path, tier in expected.items():
        assert rp.classify(path, rules) == tier, path


def test_root_review_md_is_not_the_template():
    assert "<例如" not in ROOT_REVIEW_MD
    for section in ("## What Important means here", "## Do not report", "## Always check"):
        assert section in ROOT_REVIEW_MD


# ---- 必要檢查不可被繞過（review-gate-bypass）----


def _job(name: str) -> str:
    """取出 jobs 下某個 job 的文字區塊（到下一個兩格縮排的 job 為止）。"""
    match = re.search(rf"^  {name}:\n(.*?)(?=^  [\w-]+:\n|\Z)", WORKFLOW, re.MULTILINE | re.DOTALL)
    assert match, name
    return match.group(1)


def _step(job: str, name: str) -> str:
    """取出 job 中名為 name 的 step 文字（到下一個 step 為止）。"""
    match = re.search(
        rf"^      - name: {re.escape(name)}\n(.*?)(?=^      - |\Z)", job, re.MULTILINE | re.DOTALL
    )
    assert match, name
    return match.group(1)


def test_plan_not_skipped_for_labels_or_forks():
    plan_if = re.search(r"^    if: (.*)$", _job("plan"), re.MULTILINE).group(1)
    assert plan_if == "github.event.pull_request.draft == false"
    assert "label.name" not in plan_if and "head.repo.full_name" not in plan_if


def test_rounds_step_modes():
    rounds = _job("plan")
    for text in (
        'if [ "$HEAD_REPO" != "$GITHUB_REPOSITORY" ]; then\n            mode=fork\n            run=false',
        (
            'elif [ "$EVENT_ACTION" = "labeled" ] && [ "$EVENT_LABEL" != "$MANUAL_LABEL" ]; then\n'
            "            mode=noop\n            run=false"
        ),
        "EVENT_LABEL: ${{ github.event.label.name }}",
        "HEAD_REPO: ${{ github.event.pull_request.head.repo.full_name }}",
        "gate: ${{ steps.gate.outputs.gate }}",
    ):
        assert text in rounds, text
    # fork 在 manual 之前判斷：fork PR 加 claude-review label 也不會 review
    assert rounds.index("mode=fork") < rounds.index("mode=manual")


def test_noop_and_fork_modes_fail_closed():
    plan = _job("plan")
    gate = _step(plan, "Gate state for non-review events")
    assert "if: steps.rounds.outputs.mode == 'noop'" in gate
    assert "--gate-state" in gate and 'python "base/${REVIEW_SCRIPTS}/review_plan.py"' in gate
    planning = _step(plan, "Plan review scope and shards")
    assert (
        "steps.rounds.outputs.mode == 'auto' || steps.rounds.outputs.mode == 'manual'" in planning
    )

    summary = _job("summary")
    fork = _step(summary, "Fail for fork pull requests")
    assert "if: needs.plan.outputs.mode == 'fork'" in fork and "exit 1" in fork
    noop = _step(summary, "Replay the last review result for other labels")
    assert "if: needs.plan.outputs.mode == 'noop'" in noop
    assert '[ "$GATE" = "pass" ]' in noop and "exit 1" in noop
    limit = _step(summary, "Block when the round limit leaves files unreviewed")
    assert "needs.plan.outputs.run != 'true' && needs.plan.outputs.mode == 'auto'" in limit


def test_failed_plan_fails_summary():
    summary = _job("summary")
    assert "    if: ${{ !cancelled() && needs.plan.result != 'skipped' }}" in summary
    failed = _step(summary, "Fail when planning did not finish")
    assert "if: needs.plan.result != 'success'" in failed and "exit 1" in failed
    # 必須是第一個 step，後面的 step 不帶 always()，失敗後不會再執行
    assert summary.index("Fail when planning did not finish") < summary.index("uses:")
    assert "always()" not in summary


def test_base_scripts_checked_before_use():
    plan = _job("plan")
    base = _step(plan, "Checkout base branch review rules")
    assert "            REVIEW.md\n            ${{ env.REVIEW_SCRIPTS }}" in base
    check = _step(plan, "Check review scripts on base")
    assert '[ -f "base/${REVIEW_SCRIPTS}/review_plan.py" ]' in check and "exit 1" in check
    assert plan.index("Check review scripts on base") < plan.index("Gate state for non-review")


def test_summary_scripts_from_base():
    summary = _job("summary")
    checkout = summary.split("uses: actions/checkout@v6", 1)[1].split("\n      - ", 1)[0]
    assert "ref: ${{ github.event.pull_request.base.ref }}" in checkout
    assert "path: base" in checkout
    assert "HEAD_SHA" not in checkout
