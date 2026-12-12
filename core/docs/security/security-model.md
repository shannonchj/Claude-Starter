# 安全模型

AI 協作的安全控制分成多層，每層各有職責與限制。**任何一層都不是唯一防線**；Prompt 規則與 regex hook 尤其不能當成安全隔離。

## 控制層

| 層 | 職責 | 不應單獨依賴它完成 | 本模板對應 |
|---|---|---|---|
| Instructions / Rules | 行為指引、操作流程、何時要詢問 | 強制安全限制（模型可能誤解或被注入的內容影響） | `CLAUDE.md`、skills |
| Tool Allowlist | 限定 agent 可用的工具 | OS 層級的檔案 / 網路隔離 | agents frontmatter 的 `tools` |
| Permission | 工具與操作的允許 / 詢問 / 拒絕 | 完整防止間接命令（`bash -c`、script 內的操作） | `.claude/settings.json` 的 `permissions` |
| Hook | 確定性檢查、阻擋、提示 | 完整解析所有 shell 語法 | `.claude/hooks/`，見 hooks README |
| Sandbox | OS 層級的檔案系統與網路隔離（僅 shell 命令） | 業務正確性與測試；檔案工具、MCP、hooks 不在 sandbox 內 | 可選，見 `sandbox-policy.md` |
| CI | 對產出執行可重複的品質檢查 | 防止 agent 在本機的外部操作 | `.github/workflows/` |

## 預設政策

- Agent 在 repository 內完成工作；寫入 repository 以外的路徑需要使用者額外授權
- 不讀取、不使用 production secrets；需要設定值時詢問使用者或參考 `.env.example`
- 不連接 production database；本地測試 DB 使用專用帳號與可重建的資料
- Network 依任務需求開啟，預設最小化；安裝套件或執行外部下載的腳本需先詢問
- External mutation（push、PR、deployment、外部 API 寫入、DB 寫入）需明確確認；`/ship-pr` 的授權範圍見 `.claude/skills/ship-pr/SKILL.md`
- Deployment、production 操作不屬於一般開發授權

## Subagent 的唯讀限制

code-reviewer、verifier、security-reviewer、migration-reviewer（python-fastapi）標示為唯讀，但「不可修改」是**提示詞約束**，不是權限隔離：

- frontmatter 的 `tools` 沒有 Edit / Write，但有 Bash；Bash 可以改檔，也能改 git 狀態
- subagent 繼承專案的 permission allow 清單，例如 `git add`、`git switch` 與技術棧的 `uv run …`，這些指令不經詢問就會執行
- 偵測方式：verifier 會比對執行前後的 `git status --porcelain`，不同時列入 Failures；其他唯讀 agent 沒有這項檢查，主對話整合結果前可自行比對
- 需要更強的隔離時：開啟 sandbox（見 [sandbox-policy.md](sandbox-policy.md)），並把 allow 清單縮到最小

architect、researcher 沒有 Bash，只能讀取。

MCP server 擴大了 agent 可接觸的範圍，規範見 [MCP 安全規範](../integrations/mcp/security.md)。

細節：[permission-policy.md](permission-policy.md)、[sandbox-policy.md](sandbox-policy.md)、`.claude/hooks/README.md`。
