"""core PR review workflow 與相關文件的字串檢查（不引入 YAML 依賴）。"""

from __future__ import annotations

import re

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
