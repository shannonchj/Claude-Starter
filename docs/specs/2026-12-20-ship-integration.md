# 交付流程改用內建 `/ship`：`/pre-ship` 把關 commit，`/ship` 負責 push 之後

- 日期：2026-12-20
- 分支：`chore/ship-integration`
- 來源：Claude Code 官方文件 code.claude.com/docs/en/ship-command、code.claude.com/docs/en/pr-steward-pull-requests
- 後續：D1、D2 由 [2026-12-20-review-split.md](2026-12-20-review-split.md) 取代（`/pre-ship` 改名 `/ship-pr` 並延伸到開 PR，不用內建 `/ship`）

## 背景

內建 `/ship` 的行為（官方文件）：

- 分支上還沒有 PR 時，會以使用者身分 commit **所有**未提交的變更（含新檔）、push、開 PR；機密檢查只看檔名，不看內容
- 公開 repo 中不會自己 commit，只推送 default branch 以外分支上的既有 commit
- 它自己的 commit、push、開 PR 由 Claude Code 直接執行，不觸發 PreToolUse hooks，也不經 auto mode 檢查
- 開 PR 後用 `/code-review` 審查，再 watch 最多 7 天；watch 讀 `.claude/skills/steward/SKILL.md` 作為 repo 規則
- watch 期間 Claude 的 git 指令寫成 `git -c core.hooksPath=/dev/null <fetch|merge|commit|push>`

原本的 `/ship-pr` 自己做 commit → push → 開 PR，和 `/ship` 重疊，而且 `/ship` 的 commit 會繞過 `/ship-pr` 的明確路徑 staging 與內容檢查。

## 決策

| # | 決策 | 理由 |
|---|---|---|
| D1 | `/ship-pr` 改名為 `/pre-ship`，只做到 commit：範圍確認、機密路徑與內容檢查、Quality Gate、明確路徑 commit、確認工作區乾淨 | 與 `/ship` 前後使用、不重疊；名稱表達「在 /ship 之前」。不叫 `ship-*` 以免與內建 `ship`、`ship-local` 混淆 |
| D2 | push、開 PR、審查、watch 全部交給內建 `/ship`；`/pre-ship` 永遠不 push、不開 PR | 避免兩處各有一套 push / PR 規則 |
| D3 | `/pre-ship` commit 後檢查 `git status --porcelain`，有未提交檔案時只給使用者 `git stash push -u -- <file>`，Claude 不自己 stash | `/ship` 會把它們一起 commit；watch 期間 Claude Code 本身也拒絕 `git stash` |
| D4 | 新增 `core/.claude/skills/steward/SKILL.md`（`user-invocable: false`）作為 watch 的 repo 規則 | 判斷依據 `scripts/check.sh`；不改強制層與驗收測試；不動依賴；Nit 不修 |
| D5 | `scripts/check.sh` 最前面加機密內容掃描（`git grep -lIE --untracked`，只印檔名；模式與 `pre_commit_gate.py` 的 `SECRET_CONTENT` 一致），不在 git repo 時 BLOCKED | `/ship` 自己的 commit 與 push 不經任何 PreToolUse hook。push 前擋得住機密內容的只有 `/pre-ship` 在 commit 前跑的 check.sh；CI 在 push 後才跑，只能偵測（機密要立即撤銷）。只印檔名是避免機密進 CI log 與 Claude 的 context |
| D6 | `block_dangerous_bash.py` 放行 watch 的 `-c core.hooksPath=/dev/null`（選項 B），條件全部符合才放行：命令恰好是單一 `git -c core.hooksPath=<null> <fetch\|merge\|commit\|push> …`；repo 沒有 `core.hooksPath` 設定且 hooks 資料夾只有 `*.sample`；push 只在確定推到遠端同名的目前分支時放行（`push`、`push <remote>`、`push <remote> <目前分支>`；目前分支不是 main/master；沒有 `remote.*.push`、`remote.*.mirror`；`push.default` 未設定或為 simple / current） | 沒有 git hook 時 `/dev/null` 沒有跳過任何東西；裝了 hook 就恢復阻擋。push 以允許清單檢查目標，因為 `RULES` 的 regex 對夾了 `-c` 的 push 比對不到，且 `heads/main`、`push.default=upstream` 等寫法或設定都會推到 main（PR #23 審查發現） |
| D7 | Meta 層：根目錄 `CLAUDE.md` 與 `.claude/hooks/pre_commit_gate.py` docstring 改正「包括內建 /ship」的錯誤說法（docstring 由使用者手動修改） | `/ship` 自己的 commit 不經過 commit 關卡；本 repo 是公開 repo，`/ship` 不會自己 commit |
| D8 | core 的 permission ask 加入 `Bash(gh pr create:*)` | 已沒有 skill 需要 Claude 直接開 PR；內建 `/ship` 自己的 `gh` 不經過 permission，不受影響。代價：雲端 session / Project thread 若以 `gh pr create` 開 PR 會停下詢問 |

## 使用方式

見 README「交付流程：`/pre-ship` → `/ship`」與 `core/.claude/skills/pre-ship/SKILL.md`。

## 驗收

| AC | 內容 | 驗證 | 狀態 |
|---|---|---|---|
| AC1 | `/pre-ship` 不含 push / PR 指示；授權只到 commit；commit 後檢查工作區、stash 只給使用者 | 自動：`tests/test_skill_contracts.py`、`test_template_structure.py::test_pre_ship_does_not_need_denied_git_commands` | [x] |
| AC2 | steward 規則檔 frontmatter 與內容 | 自動：`test_template_structure.py::test_steward_house_rules` | [x] |
| AC3 | check.sh 機密掃描與 `SECRET_CONTENT` 一致；含 token 時失敗、排除與 gitignore 正確 | 自動：`tests/test_secret_scan_consistency.py`；產生的專案手動試過一次 | [x] |
| AC4 | watch 的 hooksPath 例外只在全部條件符合時放行 | 自動：`tests/hooks/test_block_dangerous_bash.py` 的 `test_watch_*` | [x] |
| AC5 | `/pre-ship` → `/ship` 實際交接、watch 推送、有 hook 時被擋 | 手動：M36–M38 | [ ] |
| AC6 | `gh pr create` 在 core ask 清單、不在 allow | 自動：`test_skill_contracts.py::test_ask_covers_gh_pr_create` | [x] |

## 已知限制

- `git -c core.hooksPath=/dev/null rebase …`、`am …`：只有 commit / push 檢查 hooksPath（既有缺口，寫在 `core/.claude/hooks/README.md`）
- 專案裝了 git hooks 時，watch 只能審查與回覆，修正要由使用者在 session 中下訊息觸發

## 升級既有專案

見 README「升級既有專案」。
