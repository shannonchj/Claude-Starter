# MCP 安裝與移除

依 code.claude.com/docs/en/mcp（2026-11-29 查證）。

## Scope

| Scope | 存放位置 | 適用 |
|---|---|---|
| local（預設） | 個人、只對目前專案生效，不進 git | 需要個人 token 的 server |
| project | 專案根目錄 `.mcp.json`，進 git 與團隊共用 | 不需要 secret、團隊都要用的 server |
| user | 個人、所有專案 | 個人常用工具 |

`claude mcp add` 未指定時寫入 local scope；加 `--scope project` 或 `--scope user` 改變位置。
從 `.mcp.json` 載入的 project server 第一次使用時需要確認；clone 下來、尚未信任的資料夾中，committed 的 `enableAllProjectMcpServers` / `enabledMcpjsonServers` 會被忽略。

## 指令

```bash
claude mcp add --transport http <name> <url>              # 新增 remote server（local scope）
claude mcp add --transport http <name> <url> --scope project
claude mcp add-json <name> '<json>'                       # 以 JSON 新增（例如需要 headers）
claude mcp list                                           # 列出 server
claude mcp get <name>                                     # 查看單一 server
claude mcp remove <name> --scope <scope>                  # 移除
```

Claude Code 內執行 `/mcp` 檢查 server 狀態。

## 合併範例到 `.mcp.json`

`examples/` 中的檔案都是完整的 `{"mcpServers": {...}}`。要放進 project scope 時，把 `mcpServers` 底下的項目合併進專案根目錄的 `.mcp.json`；需要 token 的範例改用 local scope：

```bash
claude mcp add-json github "$(jq -c '.mcpServers.github' docs/integrations/mcp/examples/github-readonly.json)"
```

注意：http server 必須有 `"type": "http"`；只有 `url` 沒有 `type` 會被當成 stdio 而出錯。

## 環境變數展開

依官方文件摘要：`.mcp.json` 的 `command`、`args`、`env`、`url`、`headers` 支援 `${VAR}` 與 `${VAR:-default}`；未設定且沒有預設值時保留字面 `${VAR}` 並顯示警告。

**待實測**（見 starter repo 的手動驗證紀錄 M16）：

| 項目 | 實測結果 | Claude Code 版本 |
|---|---|---|
| headers 中 `${VAR}` 未設定時的行為 | 未驗證 | — |
