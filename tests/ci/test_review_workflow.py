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
    assert 'python "${REVIEW_SCRIPTS}/review_plan.py"' in WORKFLOW
    assert 'python "${REVIEW_SCRIPTS}/review_summary.py"' in WORKFLOW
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
