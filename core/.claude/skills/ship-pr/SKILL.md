---
name: ship-pr
description: 交付到開 PR：確認範圍、檢查機密路徑與內容、跑 Quality Gate、以明確路徑 commit，再 push 並開 PR。正式審查交給 GitHub workflow，watch 由使用者輸入 /steward +github-actions 啟動。只在使用者明確輸入 /ship-pr 時執行。
disable-model-invocation: true
argument-hint: "[commit 的補充說明]"
---

# 交付到開 PR

授權規則：`/ship-pr` 是一次性授權：只涵蓋執行前列出的分支建立、commit、push 與開 PR；deploy、production、資料庫變更、force push、修改 git 設定都不在範圍內

分工（前後使用，不重疊）：

| 步驟 | 由誰做 |
|---|---|
| commit 前想先看一下（選用） | 使用者自己輸入 `/code-review` |
| 確認範圍、機密路徑與內容檢查、Quality Gate、以明確路徑 commit、確認工作區乾淨、push、開 PR | `/ship-pr`（本 skill） |
| 正式審查 | GitHub workflow `claude-code-review.yml`（PR 開啟與每次 push 時觸發） |
| watch（修 CI、處理審查意見、推修正） | 使用者之後輸入的 `/steward +github-actions` |
| 合併 | 使用者 |

日常交付不用內建 `/ship`：它一定會在本地再跑一次 `/code-review`，與 GitHub workflow 重複。

本流程永遠不做：force push、push 到 main / master、draft PR、deploy、production 操作、資料庫變更（migration、寫入）、修改 git 設定或 remote、合併 PR、替使用者執行 `/steward`。

任何一步失敗就停下來回報，不要跳過。

1. **分支檢查**：執行 `git branch --show-current` 與 `git remote -v`，只檢查不切換。
   - 如果在 main / master：擬定 `feat/<slug>` 或 `fix/<slug>` 分支名稱，列進第 4 步，同意後才建立。
   - 沒有 remote 時不新增，只做到 commit（第 10、11 步跳過），在第 12 步提醒。
   - 有 `gh` 時用 `gh pr view --json url,state,isDraft` 確認目前分支是否已有 PR（沒有 PR 時指令會失敗，屬正常），結果列進第 4 步。
2. **列出候選變更**：`git status --porcelain` 與 `git diff --stat`。
   - 先依 `/progress` 的規則更新 `docs/progress.md`（進度沒變就不改），再列出變更；有更新時它必須列入第 4 步的檔案清單，避免 commit 後仍有未提交的修改。
   - 排除與本次任務無關的修改、暫存檔、產出物、本機設定（如 `.claude/settings.local.json`、`CLAUDE.local.md`）。
3. **敏感檔案檢查**：對候選檔案逐一檢查，命中任何一項就停下並回報，不可 stage。
   - 路徑：`.env`、`.env.*`（`.env.example` 除外）、`*.pem`、`*.key`、`*.p12`、`*.pfx`、`id_rsa`、`id_ed25519`、`credentials.json`、`secrets/` 下的檔案
   - 內容：`git diff` 中出現 `PRIVATE KEY-----`、`AKIA` 開頭的 AWS key、`ghp_` / `github_pat_`、`xoxb-` / `xoxp-`、明顯的密碼或 token 字串
   - 其他：大型二進位檔、資料庫 dump、含真實個資的測試資料
4. **列出授權範圍**：執行任何寫入前（第 2 步更新 `docs/progress.md` 除外），向使用者列出本次 /ship-pr 將做的事：
   - branch 名稱（需要新建時標明）
   - 要 stage 的檔案清單（逐一列出路徑）
   - commit 訊息草稿（若拆多個 commit，各自的檔案清單）
   - push 目標：remote 與 branch（沒有 remote 時標明「只 commit，不 push、不開 PR」）
   - PR：base 與 head 分支、標題與描述草稿；分支已有 PR 時標明「只 push，不另開 PR」
   - 等待使用者明確同意（例如「照此範圍執行」）才進入第 5 步。
   - 使用者回覆中有任何修改（加減檔案、改 commit、改 branch、改 PR 內容等）不等於同意：依修改重新列出完整範圍，再次詢問，得到明確同意才繼續。
5. **建立分支與 Stage**：需要新分支時才 `git switch -c <branch>`（第 4 步列出的名稱）。Stage 只用明確路徑 `git add -- <path> ...`，不可使用 `git add .`、`git add -A`、`git add --all`、`git commit -a`。
6. **確認 staged 內容**：`git diff --cached --stat` 與 `git diff --cached`。
   - staged 檔案與第 4 步清單不一致時停下回報。
7. **品質檢查**：執行 CLAUDE.md「Quality Gate」的完整驗證（`sh scripts/check.sh`，含機密內容掃描）；缺少工具或指令仍是佔位時停下回報 BLOCKED。
   - 有失敗時先修正（需要時才執行「Lint 自動修正」），修完重跑，全部通過才繼續；修正產生的新檔案若不在第 4 步清單內，須重新列出範圍並詢問。
8. **Commit**：`git commit`，依第 4 步列出的 commit 數量、訊息與檔案清單，訊息依 CLAUDE.md「Git」規範撰寫。
   - 標題 72 字元內；內文說明「為什麼」改。補充說明：$ARGUMENTS
   - 多個獨立主題要分開 commit 時，在第 4 步就列出；同意後才想拆或合併，須重新列出範圍並詢問。
9. **確認工作區乾淨**：執行 `git status --porcelain`。
   - 有輸出時逐一列出未提交與未追蹤的檔案，說明 watch 推修正時可能把它們混進去，並給使用者暫存指令讓使用者**自己**執行：`git stash push -u -- <file> ...`（逐一列出路徑）。
   - Claude 不自己 stash、不刪除、不 restore 這些檔案；要放進這次變更的檔案請使用者重新執行 /ship-pr。這一步不影響第 10、11 步。
10. **推送**：`git push -u <remote> <branch>`（第 4 步列出的 remote 與 branch）。watch 還沒啟動，可以設 upstream。
    - 被拒絕（例如遠端有新 commit）時停下回報，不要 force push、不要自己 rebase。
11. **開 PR**：分支已有 PR 時跳過（push 已觸發新一輪審查）。否則 `gh pr create --base <base> --head <branch> --title <標題> --body <描述>`，用第 4 步列出的內容。
    - 描述包含：摘要、變更項目、測試方式（Quality Gate 結果）、相關規格。
    - 不要開 draft PR（workflow 不審 draft）。
    - 沒有 `gh` 或 `gh` 未登入時，提供標題與描述讓使用者自己貼上開 PR。
12. **回報**：
    - 分支名稱
    - commit 結果（SHA 與標題）
    - 工作區是否乾淨（不乾淨時附第 9 步的檔案清單與 `git stash push -u -- ...` 指令）
    - push 結果與 PR 連結；沒有 remote 時提醒：要先設定 remote 才能 push 與開 PR
    - 下一步：輸入 `/steward +github-actions` 啟動 watch；正式審查約 3 分鐘後在 PR 上開始，合併仍由使用者決定

**需要重新詢問的情況**：使用者修改第 4 步範圍、要 stage 第 4 步未列出的檔案、更換 branch 或 PR base、Quality Gate 的修正產生範圍外的檔案、任何本流程排除的操作。
