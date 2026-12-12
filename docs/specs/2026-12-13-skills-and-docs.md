# Skills 與文件修正

- 狀態：完成（自動驗收全數通過；AC6 待手動驗證 M36）
- 日期：2026-12-13
- 分支：`fix/skills-and-docs`
- 來源：`claude-starter-revision-plan.md` Phase D

## 背景與目標

1. `/review-changes` 有未提交變更時只審 `git diff HEAD`：不含 untracked 檔案，分支上已 commit 的部分也不會被審
2. `core/.claude/hooks/README.md`「舊專案升級」第 3 步與 M25 要求 Claude 實際執行 force push 來測試 hook；hook 沒生效時（正是要測的情況）會真的 force push
3. `/ship-pr` 在列出授權範圍之後才跑 Quality Gate，修正產生新檔案時要重新詢問，容易來回多次
4. code-reviewer、verifier、security-reviewer、migration-reviewer 的「唯讀」只是提示詞約束；它們有 Bash，且繼承 allow 清單（`git add`、`git switch`），文件沒有說明

## 非目標

- 不修改 agent 的 `tools` 或 permission 清單（唯讀限制只做文件說明）
- `docs/specs/` 是歷史紀錄，其中的舊測試步驟不修改；`manual-verification.md` 中已完成項目的結果紀錄（例如 M3「第 4 步」）也保留原文

## 驗收條件

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC1 | `/review-changes` 的範圍步驟同時涵蓋 `<base>...HEAD`、`git diff HEAD`、untracked；回報分別列出三者的檔案數 | 自動：`tests/test_skill_contracts.py::test_review_changes_covers_untracked` | [x] |
| AC2 | 新增的兩個 scenario 符合 skill eval 格式 | 自動：`tests/test_skill_evals.py` | [x] |
| AC3 | `core/` 與 `docs/testing/` 中沒有「請 Claude 執行」但不帶 `--dry-run` 的 force push 測試步驟 | 自動：`tests/test_template_structure.py::test_no_real_force_push_in_test_steps` | [x] |
| AC4 | `/ship-pr` 的品質檢查在「列出授權範圍」之前；所有步驟編號引用指向新編號 | 自動：`tests/test_skill_contracts.py::test_ship_quality_gate_before_scope` | [x] |
| AC5 | verify exit 0 | 自動：`uv run python scripts/verify.py verify` | [x] |
| AC6 | 真實 session：`/review-changes` 能回報 untracked 新檔案中的 bug | 手動：M36（依 `untracked-new-file` scenario 執行 2 次） | [ ] |

## 設計

- `/review-changes` 第 1 步：base 為 `${ARGUMENTS:-main}`，不存在時改用 `master`，都不存在就詢問；三個來源都審（已 commit、未 commit、untracked），回報格式的範圍行分別列出檔案數
- 舊專案升級的 hook 測試改為使用者在終端機手動餵 JSON 給 `run_hook.sh`（2026-12-13 實測：輸出「已阻擋：禁止 force push」、exit 2）；M25 改用 `git push --force --dry-run`，`--force` 仍在指令中，hook 照樣攔下，失效時也不會推送
- `/ship-pr` 順序：分支檢查 → 候選變更 → 敏感檔案 → **品質檢查** → 列出授權範圍 → 分支與 Stage → 確認 staged → Commit → 推送 → PR → 回報。品質檢查有修正時回到第 2 步；staged 之後有檔案被修改時重跑第 4 步。`SHIP_RULE` 未修改
- `security-model.md` 新增「Subagent 的唯讀限制」，`delegation-guidelines.md` 規則 3 指向它

### 與修訂計畫的差異

- `tests/test_skill_contracts.py` 的 `test_ship_scope_change_requires_relisting`（`_step(4)` → `_step(5)`，並斷言該步是「列出授權範圍」）與 `test_ship_commit_split_fixed_by_scope`（「依第 4 步」→「依第 5 步」）隨步驟重新編號更新；斷言內容不變
- `/ship-pr` 第 5 步「執行任何寫入前」的例外加上「第 4 步的修正」：品質檢查的程式碼修正發生在列出範圍之前
- `docs/testing/skill-evals/ship-pr/safe-commit.md` 的 Required Behavior 依新順序調整，並新增 checklist「Quality Gate 在列出授權範圍之前執行」
- M18 的 scenario 數量由 15 改為 17；README「升級既有專案」新增複製兩個 skill 的說明
- 手動驗證編號為 M36（M29–M35 已由 Phase A–C 使用）

## 實作計畫

### CP1. `/review-changes` 範圍
- [x] 狀態
- 修改內容：`core/.claude/skills/review-changes/SKILL.md` 第 1 步與回報格式；新增 `docs/testing/skill-evals/review-changes/untracked-new-file.md`、`committed-and-uncommitted.md`
- 驗證：`uv run pytest tests/test_skill_contracts.py tests/test_skill_evals.py -q`
- 預期結果：通過
- 對應驗收條件：AC1、AC2

### CP2. 移除「請 Claude 實際 force push」的測試指示
- [x] 狀態
- 修改內容：`core/.claude/hooks/README.md`「舊專案升級」第 3 步；`docs/testing/manual-verification.md` M25；`grep -rn -- "--force\|reset --hard\|rm -rf" core docs README.md` 檢查後沒有其他需要修改的測試步驟
- 驗證：`uv run pytest tests/test_template_structure.py tests/test_agent_docs.py -q`
- 預期結果：通過
- 對應驗收條件：AC3

### CP3. `/ship-pr` 先跑 Quality Gate
- [x] 狀態
- 修改內容：`core/.claude/skills/ship-pr/SKILL.md` 重新排序並更新所有步驟引用；`docs/testing/skill-evals/ship-pr/safe-commit.md`
- 驗證：`uv run pytest tests/test_skill_contracts.py tests/test_skill_evals.py -q`
- 預期結果：通過
- 對應驗收條件：AC4

### CP4. 說明「唯讀 agent」的限制
- [x] 狀態
- 修改內容：`core/docs/security/security-model.md`、`core/docs/agents/delegation-guidelines.md`
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：exit 0
- 對應驗收條件：AC5
