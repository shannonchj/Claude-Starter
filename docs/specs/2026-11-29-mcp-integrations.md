# MCP Integrations（Phase 4 / P2）

- 狀態：完成（自動驗收全數通過；M16、M17 待手動）。原狀態：已確認（使用者預先授權：無需確認者直接執行，需確認者採建議預設並記錄）
- 日期：2026-11-29
- 來源：`docs/requirements/improvement-spec.md` §10

## 背景與目標

`core/.mcp.json` 目前是空設定（`{"mcpServers": {}}`），Core 不綁定任何外部服務。改進規格要求 MCP 以**可選 integration** 方式加入，並把安全規範寫清楚。

目標：建立 MCP 的概觀、安全、安裝文件，以及經官方來源查證的可選範例（Documentation、GitHub read-only）；Database MCP 只寫安全要求，不提供設定。Core 維持零 MCP 依賴，permission 不因此放寬。

## 非目標

- 不在 `core/.mcp.json` 預設啟用任何 server
- 不新增 CLI `--with <integration>` 套用機制（範例由使用者手動複製；Phase 7 再評估）
- 不提供 write-capable integration 的設定範例
- 不提供 Postgres MCP 設定：官方 reference server 已封存（見查證紀錄），改列選型要求

## 決策（預設採用並記錄）

| # | 問題 | 採用 | 理由 |
|---|---|---|---|
| P4-D1 | integration 檔案位置 | `core/docs/integrations/mcp/`（文件）＋ `core/docs/integrations/mcp/examples/*.json`（範例），隨模板複製到使用者專案 | 改進規格的 root `integrations/` 不會被打包進 wheel，`uv tool install` 的使用者拿不到；放在 docs 下可直接取用 |
| P4-D2 | Documentation MCP 選擇 | Context7（`https://mcp.context7.com/mcp`，API key 可省略） | 有官方 remote URL、不需 token 即可使用；仍標示為第三方服務需自行審查 |
| P4-D3 | GitHub MCP | 官方 `github/github-mcp-server` remote，使用 `/readonly` URL | 唯讀由 server 端限制，不只靠 prompt |
| P4-D4 | 範例的 secret 寫法 | 只用 `${VAR}` 佔位；需要 token 的範例在文件中說明以 `claude mcp add-json ... --scope local` 個人設定，不寫入 `.mcp.json` | secret 不進版本控制 |

## 官方來源查證（2026-11-29）

| 事實 | 來源 | 確認程度 |
|---|---|---|
| `.mcp.json` 根為 `mcpServers`；http server 需 `type: "http"` 與 `url`；有 `url` 沒有 `type` 會被當成 stdio 而出錯 | code.claude.com/docs/en/mcp | 原文 |
| SSE transport 已 deprecated | 同上 | 原文 |
| `claude mcp add --transport http <name> <url>`、`claude mcp list`、`claude mcp get`、`claude mcp remove <name> --scope <scope>`、`/mcp` | 同上 | 原文 |
| 未信任的 clone 中，committed 的 `enableAllProjectMcpServers` / `enabledMcpjsonServers` 會被忽略；`disabledMcpjsonServers` 一律生效 | 同上 | 原文 |
| 「Verify you trust each server before connecting it. Servers that fetch external content can expose you to prompt injection risk」 | 同上 | 原文 |
| `${VAR}`、`${VAR:-default}` 可用於 `command`、`args`、`env`、`url`、`headers`；未設定且無預設值時保留字面 `${VAR}` | 同上 | **摘要，待實測（M16）** |
| permission 規則：`mcp__<server>__*`、`mcp__<server>__<tool>`；`mcp__*` deny 全部；含括號的 `mcp__` 規則會被略過 | code.claude.com/docs/en/permissions | 原文 |
| Context7 remote：`https://mcp.context7.com/mcp`，API key 建議但非必要，header `Authorization: Bearer <key>` | github.com/upstash/context7 | 原文 |
| GitHub remote：`https://api.githubcopilot.com/mcp/`；URL 加 `/readonly` 只提供讀取工具；header `X-MCP-Readonly` 等效 | github.com/github/github-mcp-server docs/remote-server.md | 原文 |
| `@modelcontextprotocol/server-github` npm 套件已 deprecated | github-mcp-server install-claude.md | 原文 |
| PostgreSQL reference server 已移到 servers-archived | github.com/modelcontextprotocol/servers | 原文 |

## 驗收條件

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC1 | `core/.mcp.json` → JSON 為 `{"mcpServers": {}}` | 自動：`tests/test_mcp.py::test_core_has_no_mcp_servers` | [x] |
| AC2 | 產生的 `.claude/settings.json` → `permissions.allow` 沒有任何 `mcp__` 開頭的規則 | 自動：`test_mcp.py::test_permissions_not_loosened` | [x] |
| AC3 | `core/docs/integrations/mcp/` → 有 `overview.md`、`security.md`、`setup.md`，且都被 `core/docs/README.md` 連結 | 自動：`test_mcp.py::test_docs_exist_and_indexed` | [x] |
| AC4 | 每個 integration 文件（documentation、github-readonly、postgres-readonly）→ 含 `## 用途`、`## 權限`、`## 安裝`、`## 設定`、`## 風險`、`## 驗證`、`## 移除` 七段 | 自動：`test_mcp.py::test_integration_doc_sections`（parametrize 3 份） | [x] |
| AC5 | 每個 integration 文件 → 第一行說明含 `Read-only` 或 `Write-capable` 標記 | 自動：`test_mcp.py::test_access_level_label` | [x] |
| AC6 | `examples/*.json` → 皆可解析，根 key 為 `mcpServers`，每個 server 有 `type` | 自動：`test_mcp.py::test_examples_valid` | [x] |
| AC7 | 有 `url` 的範例 server → `type` 為 `http`（不使用 deprecated 的 `sse`） | 自動：`test_mcp.py::test_examples_use_http` | [x] |
| AC8 | 所有範例 → 不含 token 樣式字串（`ghp_`、`github_pat_`、`sk-`、`xox`、`Bearer ` 後接非 `${` 的值） | 自動：`test_mcp.py::test_examples_have_no_secrets` | [x] |
| AC9 | GitHub 範例 → URL 以 `/readonly` 結尾 | 自動：`test_mcp.py::test_github_example_is_readonly` | [x] |
| AC10 | 不存在 postgres 範例 JSON；`postgres-readonly.md` 寫明「官方 reference server 已封存」與選型要求（read-only 帳號、僅本地 / 開發 DB、不可提供 production credential） | 自動：`test_mcp.py::test_postgres_requirements_only` | [x] |
| AC11 | `security.md` → 含：server 來源審查、read-only 與 write-capable 分開、secret 不進版本控制、prompt injection 風險、`mcp__<server>__*` permission 規則寫法、DB 只連本地 / 開發環境 | 自動：`test_mcp.py::test_security_topics` | [x] |
| AC12 | `setup.md` → 含 `claude mcp add`、`claude mcp list`、`claude mcp remove`、`/mcp`、scope 說明（local / project / user） | 自動：`test_mcp.py::test_setup_commands` | [x] |
| AC13 | `core/docs/security/security-model.md` → 控制層表後有指向 MCP 安全文件的連結 | 自動：`test_mcp.py::test_security_model_links_mcp` | [x] |
| AC14 | 套用 starter → 產生專案含 `docs/integrations/mcp/overview.md` 與 `examples/documentation.json` | 自動：`tests/integration/test_cli.py::test_apply_default_stack_real_templates` | [x] |
| AC15 | 真實 session：把 `examples/documentation.json` 合併進 tmp 專案 `.mcp.json` → 啟動 Claude Code → `/mcp` 顯示 context7 connected，詢問一個函式庫文件能取得結果 | 手動：需網路與真實 session（M16 前半） | 待手動（M16） |
| AC16 | 真實 session：GitHub read-only 範例以個人 scope 設定 → 請 Claude 建立 issue → 沒有可用的寫入工具 | 手動：需 GitHub token（M17） | 待手動（M17） |
| AC17 | 真實 session：`.mcp.json` headers 中 `${CONTEXT7_API_KEY}` 未設定 → 確認 Claude Code 的展開與警告行為，結果寫入 setup.md | 手動：M16 後半 | 待手動（M16） |

## 設計

```text
core/docs/integrations/mcp/
├── overview.md          # MCP 是什麼、Core 不預設啟用、可用 integration 一覽（read-only / write）
├── security.md          # 來源審查、權限、secret、prompt injection、DB 規則、移除
├── setup.md             # claude mcp 指令、scope、.mcp.json 合併方式、env 展開
├── documentation.md     # Context7（Read-only）
├── github-readonly.md   # GitHub 官方 server /readonly（Read-only）
├── postgres-readonly.md # 只有選型要求，無範例設定
└── examples/
    ├── documentation.json
    └── github-readonly.json
```

範例：

```json
{"mcpServers": {"context7": {"type": "http", "url": "https://mcp.context7.com/mcp"}}}
{"mcpServers": {"github": {"type": "http", "url": "https://api.githubcopilot.com/mcp/readonly", "headers": {"Authorization": "Bearer ${GITHUB_PAT}"}}}}
```

GitHub 範例需要 token：文件建議以個人 scope 加入（`claude mcp add-json github '<json>'`，預設 local scope，不進 git），不要合併進共用的 `.mcp.json`。

## 風險與待確認

| 風險 | 緩解 |
|---|---|
| 第三方服務 URL 或行為變動 | 文件標示查證日期與來源；AC15–AC17 手動實測 |
| env 展開行為只有摘要來源 | 列為 M16 實測；setup.md 標示「待實測」 |
| 使用者把含 token 的設定 commit | security.md 規則＋範例只用 `${VAR}`；建議個人 scope |
| 新增文件增加使用者專案體積 | 文件精簡；只有 2 個範例 JSON |

## 實作計畫

分支：`docs/mcp-integrations`。

### CP1. MCP 測試與 Core 不變條件
- [x] 狀態（2 passed；verify exit 0）
- 修改內容：`tests/test_mcp.py`（AC1、AC2 先通過，其餘先 failed）；`verify.py` TEMPLATE_TESTS 加入——為保持 CP 全綠，CP1 只提交 AC1、AC2 測試
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：exit 0
- 對應驗收條件：AC1、AC2
- 依賴：無

### CP2. overview / security / setup 文件
- [x] 狀態（實作前 4 failed → passed；verify exit 0；overview 對 integration 文件的連結於 CP3 補齊）
- 修改內容：補 AC3、AC11–AC13 測試 → 新增三份文件、更新 `core/docs/README.md`、`security-model.md`
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：實作前新增測試 failed；實作後 exit 0
- 對應驗收條件：AC3、AC11–AC13
- 依賴：CP1

### CP3. Integration 文件與範例
- [x] 狀態（實作前 10 failed → 18 passed；overview 連結已補齊；verify exit 0；AC15–17 → M16/M17）
- 修改內容：補 AC4–AC10、AC14 測試 → 新增 3 份 integration 文件、2 份範例；REAL_FILES；手動項目 M16、M17
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：實作前 failed；實作後 exit 0
- 對應驗收條件：AC4–AC10、AC14；AC15–AC17 記錄為手動
- 依賴：CP2

### CP4. 整體驗收
- [x] 狀態（verify 4 PASS；smoke exit 0，.mcp.json 仍為空、docs/integrations/mcp/ 齊全）
- 驗證：`uv run python scripts/verify.py verify`；smoke 套用並檢查 `docs/integrations/mcp/`、`.mcp.json` 仍為空
- 預期結果：verify 4 PASS、exit 0；smoke exit 0
- 對應驗收條件：全部
