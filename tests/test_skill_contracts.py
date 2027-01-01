"""Skill / 規則文件的靜態 contract 檢查（行為面另見 docs/testing/manual-verification.md）。"""

import json

import pytest
from conftest import REPO

SHIP = (REPO / "core" / ".claude" / "skills" / "ship-pr" / "SKILL.md").read_text(encoding="utf-8")
SHIP_RULE = "`/ship-pr` 是一次性授權：只涵蓋執行前列出的分支建立、commit、push 與開 PR；deploy、production、資料庫變更、force push、修改 git 設定都不在範圍內"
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
    for item in (
        "branch",
        "檔案清單",
        "commit 訊息草稿",
        "remote",
        "base 與 head",
        "標題與描述草稿",
    ):
        assert item in scope, item


def test_ship_excluded_actions():
    for item in ("deploy", "production", "資料庫", "force push"):
        assert item in SHIP, item


def test_ship_rule_single_owner():
    """規則本文只在 SKILL.md；CLAUDE.base.md 只留索引，全域不提 /ship-pr。"""
    assert SHIP_RULE in SHIP
    for rel in ("core/CLAUDE.base.md", "user/CLAUDE.md"):
        assert "一次性授權" not in (REPO / rel).read_text(encoding="utf-8"), rel
    assert "`/ship-pr`" in (REPO / "core" / "CLAUDE.base.md").read_text(encoding="utf-8")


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


def _step(n):
    """回傳 SKILL.md 第 n 步的文字（到下一個編號步驟為止）。"""
    lines = SHIP.splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith(f"{n}. "))
    end = next((i for i, l in enumerate(lines[start + 1 :], start + 1) if l[:1].isdigit()), None)
    return "\n".join(lines[start:end])


def test_ship_branch_created_only_after_authorization():
    # M4：授權前就建立分支，屬於授權範圍外的寫入
    before = SHIP[: SHIP.index("**列出授權範圍**")]
    assert "git switch -c" not in before and "建立 `feat/" not in before
    assert "git switch -c" in SHIP[SHIP.index("**列出授權範圍**") :]


def test_ship_scope_change_requires_relisting():
    # M4：使用者修改範圍不等於同意，必須重新列出完整範圍並再次詢問
    step = _step(4)
    assert "明確同意" in step
    assert "不等於同意" in step
    assert "重新列出完整範圍" in step


def test_ship_commit_split_fixed_by_scope():
    # M4：授權後自行拆成兩個 commit，與列出的範圍不一致
    step = _step(8)
    assert "依第 4 步列出的 commit" in step
    assert "拆成多個 commit" not in step


def test_ship_pushes_and_opens_pr_after_commit():
    # 交付到開 PR；審查交給 GitHub workflow，watch 由使用者輸入 /steward，不用內建 /ship
    push, pr = _step(10), _step(11)
    assert "git push -u <remote> <branch>" in push
    assert "不要 force push" in push
    assert "gh pr create --base <base> --head <branch>" in pr
    assert "不要開 draft PR" in pr
    assert SHIP.index("**確認工作區乾淨**") < SHIP.index("**推送**") < SHIP.index("**開 PR**")
    for item in (
        "`/ship-pr`（本 skill）",
        "GitHub workflow `claude-code-review.yml`",
        "`/steward +github-actions`",
        "使用者自己輸入 `/code-review`",
        "日常交付不用內建 `/ship`",
    ):
        assert item in SHIP, item
    never = next(l for l in SHIP.splitlines() if l.startswith("本流程永遠不做"))
    for item in ("force push", "main / master", "draft PR", "合併 PR"):
        assert item in never, item


def test_ship_checks_clean_worktree_without_stashing():
    # 未提交的檔案可能在 watch 推修正時混進去；stash 由使用者自己執行
    step = _step(9)
    assert "git status --porcelain" in step
    assert "git stash push -u -- <file>" in step
    assert "**自己**執行" in step
    assert "Claude 不自己 stash" in step
    assert SHIP.index("**Commit**") < SHIP.index("**確認工作區乾淨**")


def test_ship_report_fields():
    step = _step(12)
    for item in (
        "分支名稱",
        "commit 結果",
        "工作區是否乾淨",
        "PR 連結",
        "remote",
        "`/steward +github-actions`",
    ):
        assert item in step, item


def _core_permissions():
    return json.loads((REPO / "core" / ".claude" / "settings.json").read_text(encoding="utf-8"))[
        "permissions"
    ]


def test_core_asks_before_dependency_changes():
    ask = _core_permissions()["ask"]
    for rule in (
        "Bash(uv add:*)",
        "Bash(uv lock --upgrade:*)",
        "Bash(pip install:*)",
        "Bash(npm install:*)",
        "Bash(pnpm add:*)",
        "Bash(yarn add:*)",
    ):
        assert rule in ask, rule


def test_core_asks_before_external_writes():
    ask = _core_permissions()["ask"]
    for rule in (
        "Bash(gh release create:*)",
        "Bash(gh repo delete:*)",
        "Bash(gh secret:*)",
        "Bash(gh workflow run:*)",
    ):
        assert rule in ask, rule


def test_ask_does_not_cover_stack_allow():
    """stack allow 的 uv sync 不應被 ask 攔下。"""
    assert "Bash(uv sync)" not in _core_permissions()["ask"]


def test_ask_covers_gh_pr_create():
    """/ship-pr 開 PR 時 gh pr create 仍經過 permission 詢問（強制層，與授權範圍重複是刻意的）。"""
    perms = _core_permissions()
    assert "Bash(gh pr create:*)" in perms["ask"]
    assert not [r for r in perms["allow"] if r.startswith("Bash(gh pr")]


# ---- 先寫驗收測試 ----

PLAN = (REPO / "core" / ".claude" / "skills" / "plan-feature" / "SKILL.md").read_text(
    encoding="utf-8"
)


def test_plan_feature_writes_acceptance_tests_before_checkpoints():
    step = PLAN.split("7. **先寫驗收測試**", 1)[1].split("\n\n", 1)[0]
    for item in (
        "tests/acceptance/<slug>/",
        "停下等使用者審閱",
        "test: add acceptance tests for <slug>",
        "再開始第一個 checkpoint",
        "差異測試",
    ):
        assert item in step, item
    assert PLAN.index("6. **等待確認**") < PLAN.index("7. **先寫驗收測試**")


def test_acceptance_tests_ask_before_edit():
    assert "Edit(/tests/acceptance/**)" in _core_permissions()["ask"]
    assert "Edit(/tests/acceptance/**)" not in _core_permissions()["deny"]


# ---- 雲端與 Projects ----

VERIFY_APP = (REPO / "core" / ".claude" / "skills" / "verify-app" / "SKILL.md").read_text(
    encoding="utf-8"
)
PROJECT = (REPO / "core" / "docs" / "agents" / "project-instructions.md").read_text(
    encoding="utf-8"
)


def test_verify_app_runs_real_flow_and_reports_output():
    for item in ("從乾淨狀態安裝", "啟動應用", "走一次真實流程", "「手動」", "BLOCKED", "實際輸出"):
        assert item in VERIFY_APP, item
    assert "production" in VERIFY_APP


def test_project_instructions_template():
    for item in (
        "sh scripts/check.sh",
        ".claude/skills/verify-app/SKILL.md",
        ".claude/skills/plan-feature/SKILL.md",
        "scripts/check.sh, .claude/ and .github/ are off limits",
        "so is tests/acceptance/ once I've approved it",
        "not a draft",
        "Don't use /ship-pr or /steward",
        "never merge",
        "Run three at a time at most",
    ):
        assert item in PROJECT, item


def test_plan_feature_manual_ac_uses_verify_app():
    assert "`/verify-app`" in PLAN
