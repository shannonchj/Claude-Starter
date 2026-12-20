# 審查分工：GitHub workflow 正式審查，本地 `/code-review` 選用

- 日期：2026-12-20
- 分支：`chore/review-split`
- 來源：code.claude.com/docs/en/ship-command、ship-command-troubleshooting、pr-steward-pull-requests、skills（`skillOverrides`）、settings-reference
- 取代：[2026-12-20-ship-integration.md](2026-12-20-ship-integration.md) 的 D1、D2（交付流程）；D3–D8 仍有效

## 背景

ship-integration 之後，同一個 PR 會被審查兩次：

1. 內建 `/ship` 開 PR 後一定會在本地跑 `/code-review`，沒有參數可以跳過（只能調 effort）
2. PR `opened` 觸發 `claude-code-review.yml`，之後 watch 每次 push 再觸發增量審查（自動最多 3 輪）
3. workflow 的留言作者是 `github-actions[bot]`，watch 預設不處理，所以 watch 修的是本地那一份審查，正式審查的 findings 沒人處理
4. 本地另有 `/review-changes`，是第三個審查入口

## 決策

| # | 決策 | 理由 |
|---|---|---|
| D1 | `/pre-ship` 改名為 `/ship-pr`，延伸到 push 並 `gh pr create`（非 draft）；授權涵蓋分支建立、commit、push、開 PR | 不用 `/ship` 後需要有人 push 與開 PR；`/ship-pr` 的 push 與 `gh` 經過 permission 與 hook（`gh pr create` 仍在 ask）。`ship-pr` 不是內建名稱，不會被蓋掉 |
| D2 | 正式審查只由 GitHub workflow 進行；watch 由使用者輸入 `/steward +github-actions` 啟動 | `/steward` 只開 watch、不審查；`+github-actions` 讓 watch 讀 workflow 的留言 |
| D3 | `core/.claude/settings.json` 與本 repo 根目錄加 `skillOverrides`：`ship-local: off`、`code-review: user-invocable-only` | 避免誤用 `/ship` 造成重複審查；`/code-review` 只在使用者自己輸入時執行。`/steward` 是另一個鍵，不受影響 |
| D4 | 產生器的 `merge_into_existing` 對 `skillOverrides` 逐項合併，既有同名項目保留；`merge_settings` 也逐項合併 | 原本「其他鍵既有沒有才加入」會讓已有 `skillOverrides` 的專案拿不到模板的項目 |
| D5 | steward 規則加入：workflow 留言是正式審查、同一輪修正合併成一次 push、不動 `claude-review` label | 每次 push 都會觸發新的一輪，自動只有 3 輪；label 是人工再審用的 |
| D6 | 移除 `/review-changes`；code-reviewer、security-reviewer agent 保留，description 改為只在使用者指名時委派 | 與 `/code-review` 重疊；Quality Gate 已由 `/ship-pr` 與 CI 負責 |
| D7 | CLAUDE.base 加提醒：`/code-review` 不審尚未追蹤的新檔（用 `/code-review <path>` 或 `git add -N`） | 官方文件的預設範圍不含未追蹤檔 |
| D8 | `block_dangerous_bash.py` 移到全域層（`user/hooks/`，`install_user.py` 部署）；core 與 stack settings 不可有 Bash 的 PreToolUse hook | M41 實測：專案層有 Bash 的 PreToolUse hook 時 `/steward` 拒絕啟動（`docs/testing/error_log/m41-steward-refuses-project-bash-hook.md`）。代價：雲端 session、Project thread、未部署的電腦沒有這個 guard |
| D9 | 產生器對既有專案：全域已部署（`~/.claude/settings.json` 有不經 `$CLAUDE_PROJECT_DIR` 的註冊）才移除專案層舊註冊，否則保留並警告 | 不確定時多擋，不會兩層都沒有 guard |
| D10 | 本 repo 的 `pre_commit_gate.py` 保留在專案層；本 repo 不用 watch，審查意見由使用者在 session 中要求處理 | 關卡是本 repo 專用，不適合全域 |
| D11 | watch push 的允許清單加入同名 refspec `<目前分支>:<目前分支>`（兩邊各自可寫 `refs/heads/`）；`+`、`HEAD:`、不同名仍阻擋 | M43 實測：watch 實際寫法是 `push origin feat/test:feat/test`，原允許清單沒有 refspec 而被擋（`docs/testing/error_log/m43-watch-refspec-push-blocked.md`）。來源與目標都是目前分支時，推送目標確定，安全性與 `push <remote> <目前分支>` 相同 |

## 驗收

| AC | 內容 | 驗證 | 狀態 |
|---|---|---|---|
| AC1 | `/ship-pr` 授權、範圍（remote、PR base/head、標題描述）、push / 開 PR 步驟、回報 `/steward +github-actions` | 自動：`tests/test_skill_contracts.py` | [x] |
| AC2 | steward 規則含 github-actions、single push、label | 自動：`test_template_structure.py::test_steward_house_rules` | [x] |
| AC3 | core settings 的 `skillOverrides`；合併逐項、既有優先 | 自動：`tests/unit/test_merge_settings.py` | [x] |
| AC4 | reviewer agent 只在指名時使用；`/review-changes` 已移除 | 自動：`test_agents.py::test_reviewers_only_when_named`、`tests/integration/test_cli.py` | [x] |
| AC5 | 實際交付、`skillOverrides` 生效、watch 啟動與讀留言、hook 放行 | 手動：M39–M43（使用者執行） | [ ] |
| AC6 | core 與 stack settings 沒有 Bash 的 PreToolUse hook；`user/settings.json` 註冊全域 guard；產生器依全域部署狀態移除或保留舊註冊 | 自動：`test_template_structure.py::test_project_settings_have_no_bash_pre_tool_hook`、`test_bash_guard_registered_globally`、`tests/integration/test_cli.py::test_retired_bash_hook_*`、`tests/test_install_user.py` | [x] |

## 已知限制與待確認

- `skillOverrides` 的值與 scope（Any file）來自官方文件摘要；M40 實測確認專案層設定有效（`ship-local: off` 擋下 `/ship`，`code-review: user-invocable-only` 時自動完成仍有 `/code-review`、Claude 不主動叫用）。`/skills` 不列 bundled skill，無法從清單確認
- M41 第一次實測確認：專案 `.claude/settings.json` 有 Bash 的 PreToolUse hook 時 watch 拒絕啟動，已依 D8–D10 處理，待重測
- `+github-actions` 讀取 workflow 留言的行為以 M42 實測為準

## 升級既有專案

見 README「升級既有專案」。
