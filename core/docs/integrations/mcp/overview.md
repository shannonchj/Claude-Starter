# MCP Integrations 概觀

MCP（Model Context Protocol）server 讓 Claude Code 使用外部工具與資料。本模板的原則：

- **Core 不預設啟用任何 MCP server**：`.mcp.json` 為空的 `{"mcpServers": {}}`，專案不依賴任何帳號、token 或外部服務
- **Integration 一律可選、可移除**：需要時依本目錄文件加入，不需要時移除不影響其他功能
- **先 read-only**：寫入能力（建立 issue、PR、DB 寫入）另行設計確認流程，不與 read-only 混在同一個 server 設定
- **不因導入 MCP 而放寬既有 permission**

## 可用 integration

| Integration | 權限 | 用途 | 文件 | 範例 |
|---|---|---|---|---|
| Documentation（Context7） | Read-only | 查詢函式庫 / SDK 的最新官方文件，避免使用過時記憶 | [documentation.md](documentation.md) | `examples/documentation.json` |
| GitHub | Read-only | 讀取 repository、issue、PR、CI 狀態 | [github-readonly.md](github-readonly.md) | `examples/github-readonly.json` |
| PostgreSQL | Read-only | 查詢本地 / 開發 DB 的 schema 與資料 | [postgres-readonly.md](postgres-readonly.md) | 無（只有選型要求） |

安全規範見 [security.md](security.md)，安裝與移除見 [setup.md](setup.md)。

## 使用 Documentation MCP 的流程

1. 確認任務涉及的 API / SDK 與版本（從 lockfile 或依賴設定讀取）
2. 用 Documentation MCP 查詢該版本的官方文件
3. 確認版本相容性；查不到時列為待確認事項，不可猜測
4. 寫進實作計畫時附上文件來源、版本與適用範圍
