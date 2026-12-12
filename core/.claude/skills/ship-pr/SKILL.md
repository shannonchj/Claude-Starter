---
name: ship-pr
description: 檢查、commit、推送分支並建立 Pull Request。只在使用者明確輸入 /ship-pr 時執行。
disable-model-invocation: true
argument-hint: "[PR 標題或補充說明]"
---

# 交付變更

授權規則：`/ship-pr` 是一次性授權：只涵蓋執行前列出的 commit、push、PR；超出範圍、deploy、production、資料庫變更仍需另外詢問

本流程永遠不包含：deploy、production 操作、資料庫變更（migration、寫入）、force push、修改 git 設定或 remote。

任何一步失敗就停下來回報，不要跳過。

1. **分支檢查**：執行 `git branch --show-current`，只檢查不切換。
   - 如果在 main / master：擬定 `feat/<slug>` 或 `fix/<slug>` 分支名稱，列進第 4 步，同意後才建立。
2. **列出候選變更**：`git status --porcelain` 與 `git diff --stat`。
   - 先依 `/progress` 的規則更新 `docs/progress.md`（進度沒變就不改），再列出變更；有更新時它必須列入第 4 步的檔案清單，避免 commit 後仍有未提交的修改。
   - 排除與本次任務無關的修改、暫存檔、產出物、本機設定（如 `.claude/settings.local.json`、`CLAUDE.local.md`）。
3. **敏感檔案檢查**：對候選檔案逐一檢查，命中任何一項就停下並回報，不可 stage。
   - 路徑：`.env`、`.env.*`（`.env.example` 除外）、`*.env`、`.envrc`、`.netrc`、`_netrc`、`.npmrc`、`.pypirc`、`.git-credentials`、`*.pem`、`*.key`、`*.p12`、`*.pfx`、`*.tfvars`、`id_rsa`、`id_ed25519`、`id_ecdsa`、`id_dsa`、`credentials.json`、`secrets/` 下的檔案
   - 內容：`git diff` 中出現 `PRIVATE KEY-----`、`AKIA` 開頭的 AWS key、`ghp_` / `github_pat_`、`xoxb-` / `xoxp-`、明顯的密碼或 token 字串
   - 其他：大型二進位檔、資料庫 dump、含真實個資的測試資料
4. **列出授權範圍**：執行任何寫入前（第 2 步更新 `docs/progress.md` 除外），向使用者列出本次 /ship-pr 將做的事：
   - branch 名稱與 remote（例如 `origin`）
   - 要 stage 的檔案清單（逐一列出路徑）
   - commit 訊息草稿（若拆多個 commit，各自的檔案清單）
   - PR base 與 head branch
   - 等待使用者明確同意（例如「照此範圍執行」）才進入第 5 步。
   - 使用者回覆中有任何修改（加減檔案、改 commit、改 branch 等）不等於同意：依修改重新列出完整範圍，再次詢問，得到明確同意才繼續。
5. **建立分支與 Stage**：需要新分支時才 `git switch -c <branch>`（第 4 步列出的名稱）。Stage 只用明確路徑 `git add -- <path> ...`，不可使用 `git add .`、`git add -A`、`git add --all`、`git commit -a`。
6. **確認 staged 內容**：`git diff --cached --stat` 與 `git diff --cached`。
   - staged 檔案與第 4 步清單不一致時停下回報。
7. **品質檢查**：執行 CLAUDE.md「Quality Gate」的完整驗證（Format check、Lint、型別、測試）；缺少工具或指令仍是佔位時停下回報 BLOCKED。
   - 有失敗時先修正（需要時才執行「Lint 自動修正」），修完重跑，全部通過才繼續；修正產生的新檔案若不在第 4 步清單內，須重新列出範圍並詢問。
8. **Commit**：`git commit`，依第 4 步列出的 commit 數量、訊息與檔案清單，訊息依 CLAUDE.md「Git」規範撰寫。
   - 標題 72 字元內；內文說明「為什麼」改。
   - 多個獨立主題要分開 commit 時，在第 4 步就列出；同意後才想拆或合併，須重新列出範圍並詢問。
9. **推送**：`git push -u <remote> <branch>`（第 4 步列出的 remote 與 branch）。
10. **建立 PR**：如果有 `gh` CLI，執行 `gh pr create`（base 為第 4 步列出的 branch），PR 描述包含：
    - 摘要
    - 變更項目
    - 測試方式
    - 相關規格（`docs/specs/...`）

    補充說明：$ARGUMENTS
11. 回報 PR 連結；如果沒有 `gh`，提供 PR 標題與描述讓使用者貼上。

**需要重新詢問的情況**：使用者修改第 4 步範圍、要 stage 第 4 步未列出的檔案、更換 remote 或 branch、PR base 不同、push 被拒絕需要 rebase / force、任何本流程排除的操作。
