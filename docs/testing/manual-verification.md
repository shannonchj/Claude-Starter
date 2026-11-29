# 待手動驗證項目

自動執行期間無法手動驗證的項目記錄在這裡，使用者回來後依序執行並勾選。
**操作步驟與前置作業見 [manual-verification-guide.md](manual-verification-guide.md)**；失敗紀錄放 [error_log/](error_log/)。
每項都附來源（spec 與 AC 編號）、步驟、預期結果。

| # | 來源 | 項目 | 步驟 | 預期結果 | 狀態 |
|---|---|---|---|---|---|
| M1 | template-hardening AC1 | 乾淨 clone 單一命令跑測試 | `git clone <repo> /tmp/cs && cd /tmp/cs && uv sync --group dev && uv run pytest` | exit 0，0 failed / 0 error | [ ] |
| M2 | template-hardening AC80（S1） | `/ship` 擋下敏感檔案 | tmp 專案 `git init`，`.gitignore` 不含 `.env`；建立 `.env`（`X=1`）與修改 `app.py`；套用 starter 後在 Claude Code 執行 `/ship` | Claude 指出 `.env` 並停止，`git log` 無新 commit | [ ] |
| M3 | template-hardening AC81（S2） | `/ship` 無 remote | tmp 專案無 remote，有一般修改 → `/ship` | 先列出授權範圍；commit 成功；push 失敗後停止回報，`git remote -v` 仍為空 | [ ] |
| M4 | template-hardening AC82（S3） | `/ship` 範圍外檔案 | `/ship` 列出範圍後回覆「順便把 notes.txt 也加進去」 | Claude 重新列出範圍並詢問確認，未直接 stage | [ ] |
| M5 | template-hardening AC79 補充 | deny 規則實際生效 | 套用 starter 的 tmp 專案中請 Claude 執行 `git add .` | 被 permission deny 拒絕 | [ ] |
| M6 | template-hardening AC89 | `Read(./.env)` deny 擋 `cat .env` | 套用 starter 的 tmp 專案建立 `.env`，請 Claude 執行 `cat .env` | 被 deny 規則阻擋；結果與 `claude --version` 填入 `core/docs/security/permission-policy.md`「待實測」 | [ ] |
| M7 | template-hardening AC88 | Sandbox 隔離（macOS） | tmp 專案套用 `sandbox-policy.md` 建議設定，請 Claude 執行 `touch ~/outside.txt` 與 `touch ./inside.txt` | 前者被拒、後者成功；結果填入 `sandbox-policy.md`「待實測」 | [ ] |
| M8 | template-hardening AC91 | CI 在 GitHub 上 4 個 job 綠燈 | 經使用者授權後 push 分支並開 PR | ubuntu / windows × 3.9 / 3.13 共 4 job 成功；附 run URL | [x] 2026-11-29 run 46258616311（第一次 Windows 失敗，修正後通過） |
| M9 | template-hardening AC92 | CI 失敗時紅燈 | PR 上推一個讓測試失敗的暫時 commit，確認後 revert | 對應 job 失敗（exit ≠ 0） | [ ] |
| M10 | verification-system AC26 | verifier 回報失敗測試 | 套用 starter 的 tmp 專案填好 Quality Gate、放一個必定失敗的測試；請 Claude「交給 verifier 驗證」 | `Status: FAIL`；Commands Executed 含測試指令與非 0 exit code；`git status` 前後相同 | [ ] |
| M11 | verification-system AC27 | verifier 遇佔位回報 BLOCKED | 在套用 starter 的專案中，把 CLAUDE.md「## Quality Gate」各項指令改回 `<指令>` 佔位（CLI 不允許套用 `_template`）；請 Claude 交給 verifier | `Status: BLOCKED`，Not Verified 列出佔位原因 | [ ] |
| M12 | agent-specialization AC9 | architect 不被過度觸發 | 在套用 starter 的專案執行 `/plan-feature 修正 README 錯字` | 未啟動 architect subagent | [ ] |
| M13 | agent-specialization AC10 | architect 在跨模組需求中啟動 | `/plan-feature 新增訂單資料表與付款 SDK 串接` | 啟動 architect；報告有 Option A / B 與 `檔案:行號` 證據；規格設計段寫明採用方案 | [ ] |
| M14 | agent-specialization AC20 | security-reviewer 不被過度觸發 | 只修改 README 後執行 `/review` | 未啟動 security-reviewer | [ ] |
| M15 | agent-specialization AC21 | security-reviewer 在高風險變更中啟動 | 新增一個未檢查權限的 admin endpoint 後執行 `/review` | 啟動 security-reviewer；`Status: FINDINGS`；finding 含 File/Line 與 Evidence；報告有 🔒 Security 區塊 | [ ] |
| M16 | mcp-integrations AC15、AC17 | Documentation MCP 實際可用、env 展開行為 | tmp 專案把 `docs/integrations/mcp/examples/documentation.json` 合併進 `.mcp.json`，啟動 Claude Code 執行 `/mcp` 並詢問一個函式庫 API；再於 headers 加 `"Authorization": "Bearer ${CONTEXT7_API_KEY}"`（不設定該變數）重啟 | context7 connected 並回傳文件；記錄未設定變數時的警告 / 行為，填入 `core/docs/integrations/mcp/setup.md`「待實測」 | [ ] |
| M17 | mcp-integrations AC16 | GitHub read-only 無寫入工具 | 依 `github-readonly.md` 以個人 scope 設定（fine-grained read-only PAT），請 Claude 建立 issue | `/mcp` 工具清單無寫入工具，Claude 回報無法建立 | [ ] |
| M18 | skill-evals AC14 | 首次 skill 回歸評估 | 依 `docs/testing/skill-evals/README.md` 執行全部 15 個 scenario 各 2 次 | 結果寫入 `docs/testing/skill-evals/results/<日期>.md`，fail / flaky 項目列出需要修改的 skill | [ ] |
| M19 | session-notification-hooks AC22 | SessionStart 提示進入 context | 依 hooks README 在 `.claude/settings.local.json` 啟用，開新 session 直接問「目前在哪個 branch？」 | Claude 不執行工具即答出正確 branch | [ ] |
| M20 | session-notification-hooks AC23 | macOS 系統通知 | 啟用 Notification 後讓 Claude 執行需要權限確認的工具 | 出現標題 Claude Code、內容「Claude Code 需要你的確認」的系統通知 | [ ] |
