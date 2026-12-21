# 安全模型

AI 協作的安全控制分成多層，每層各有職責與限制。**任何一層都不是唯一防線**；Prompt 規則與 regex hook 尤其不能當成安全隔離。

## 控制層

| 層 | 職責 | 不應單獨依賴它完成 | 本模板對應 |
|---|---|---|---|
| Instructions / Rules | 行為指引、操作流程、何時要詢問；實作前先寫驗收測試並由使用者審閱（寫入 `tests/acceptance/` 由 permission ask 把關） | 強制安全限制（模型可能誤解或被注入的內容影響） | `CLAUDE.md`、skills |
| Tool Allowlist | 限定 agent 可用的工具 | OS 層級的檔案 / 網路隔離 | agents frontmatter 的 `tools` |
| Permission | 工具與操作的允許 / 詢問 / 拒絕；強制層檔案（hooks、settings、`scripts/check.sh`、CI 設定）禁止以檔案工具修改 | 完整防止間接命令（`bash -c`、script 內的操作、`sed -i` 改強制層檔案） | `.claude/settings.json` 的 `permissions` |
| Hook | 確定性檢查、阻擋、提示；Stop hook 在 `scripts/check.sh` 失敗時不讓 Claude 停下 | 完整解析所有 shell 語法；Stop hook 預設只在雲端 session 執行，連續失敗 3 次後放行 | 專案層 `.claude/hooks/`；危險指令 guard `block_dangerous_bash.py` 在全域層（`install_user.py` 部署，雲端與 Project thread 沒有），見 hooks README |
| Sandbox | OS 層級的檔案系統與網路隔離（僅 shell 命令，含其子程序） | 業務正確性與測試；檔案工具、MCP、hooks 不在 sandbox 內；原生 Windows 無 sandbox | 預設開啟（macOS / Linux，由 `install_user.py` 部署到使用者層），見 `sandbox-policy.md` |
| CI | 對每個 PR 執行 `scripts/check.sh`（`check`，最前面是機密內容掃描；push 後才跑，只能偵測不能預防）；CODEOWNERS 要求強制層變更經人審核；是本機、雲端、Project thread 共同的最後防線 | 防止 agent 在本機的外部操作；需在 GitHub 設定 branch ruleset 才會擋合併 | `.github/workflows/ci.yml`、`.github/CODEOWNERS` |

## 危險指令防護的分佈

完整解析 Bash 指令的 `block_dangerous_bash.py` 只放在全域層：專案層（進 git 的 `.claude/settings.json`，以及 `settings.local.json`）只要註冊 Bash 的 PreToolUse hook，內建 `/steward` 的 watch 就會拒絕啟動，`/ship-pr` → `/steward` 交付流程會中斷。所以進 git 的專案 settings **不得**註冊 Bash PreToolUse hook（`tests/test_template_structure.py` 檢查模板與產生後的 settings），改用不是 Bash hook 的機制補底：

| 防護 | 本機（有全域層） | 本機（無全域層） | 雲端 session | Project thread |
|---|---|---|---|---|
| 全域 `block_dangerous_bash.py`（完整解析） | 有 | 無 | 無 | 無 |
| 專案 permission deny（force push、push 到 main / master、`--hard`、`git clean`、合併 PR、`rm -rf /`、`chmod 777`） | 有 | 有 | 有 | 無 |
| SessionStart 缺席提示（`session_start.py`） | 不需要 | 有 | 不提示 | 無 |
| CI、branch ruleset | 有 | 有 | 有 | 有 |

permission deny 只比對指令文字，擋不住變體（`sh -c '...'`、參數順序）；「在 main 上 commit」與 `--no-verify` 需要解析 git 狀態或參數組合，只由全域 guard 與 branch ruleset 把關。沒有全域層又不用 `/steward` 的機器可加 `--with-bash-guard`，把 guard 註冊在 `settings.local.json`（見 hooks README「可選 hooks」）。

## 預設政策

- Agent 在 repository 內完成工作；寫入 repository 以外的路徑需要使用者額外授權
- 不讀取、不使用 production secrets；需要設定值時詢問使用者或參考 `.env.example`
- 不連接 production database；本地測試 DB 使用專用帳號與可重建的資料
- Network 依任務需求開啟，預設最小化；安裝套件或執行外部下載的腳本需先詢問
- External mutation（push、PR、deployment、外部 API 寫入、DB 寫入）需明確確認；`/ship-pr` 的授權涵蓋列出的 commit、push 與開 PR，範圍見 `.claude/skills/ship-pr/SKILL.md`
- 內建 `/ship` 會 commit 工作區所有未提交的變更，機密檢查只看檔名，它自己的 commit、push、開 PR 不經過 PreToolUse hooks 與 auto mode 檢查，所以模板用 `skillOverrides` 關掉它。`/ship-pr` 在 commit 前跑 `scripts/check.sh`（含機密內容掃描），它的 push 與開 PR 經過 permission 與 hook。CI 也跑 check.sh，但那時已經 push，只能事後偵測，機密要立即撤銷。watch 由使用者輸入 `/steward +github-actions` 啟動，正式審查由 GitHub workflow 進行。watch 期間的修正規則見 `.claude/skills/steward/SKILL.md`；watch 的 `git -c core.hooksPath=/dev/null` 只在專案沒有任何 git hook 時由全域的 `block_dangerous_bash.py`（`install_user.py` 部署）放行，裝了 git hook 就阻擋（watch 只能審查與回覆）
- Deployment、production 操作不屬於一般開發授權
- Auto mode 的分類器規則（`autoMode`）只能放在使用者層 `~/.claude/settings.json`，由 claude-starter 的 `user/settings.json` 部署；專案層的 permission `ask` 規則在 auto mode 下仍會詢問

MCP server 擴大了 agent 可接觸的範圍，規範見 [MCP 安全規範](../integrations/mcp/security.md)。

細節：[permission-policy.md](permission-policy.md)、[sandbox-policy.md](sandbox-policy.md)、`.claude/hooks/README.md`。
