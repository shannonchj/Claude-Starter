# 機密保護涵蓋率

- 狀態：完成（自動驗收全數通過；AC7 待手動驗證 M37）
- 日期：2026-12-13
- 分支：`fix/secret-guard-coverage`
- 來源：`claude-starter-revision-plan.md` Phase E
- 依賴：Phase A（`generator-merge-settings`）已合併：既有專案重新執行 `claude-starter` 時，舊的 protect_files 註冊會被替換成新的 matcher

## 背景與目標

1. 專案層 `protect_files.py` 是給沒有安裝全域層的成員的後備，但它不掃 Bash，`cat .env` 會直接通過
2. `protect_files.py` 不檢查 Grep 的 `glob` 與 NotebookEdit 的 `notebook_path`；全域層雖然檢查 `glob`，但用 `is_secret(".env*")` 判斷，萬用字元比對不到
3. `test_guard_consistency.py` 只比對模式常數，沒有比對切詞與判斷邏輯
4. 機密模式缺少 `.envrc`、`.netrc`、`_netrc`、`*.env`、`.npmrc`、`.pypirc`、`.git-credentials`、`id_ecdsa`、`id_dsa`、`*.tfvars`、`~/.kube/config`、`~/.docker/config.json`

重現（2026-12-13）：上述 Grep `glob=".env*"`、`.envrc`、`prod.env`、`.netrc` 在兩支 hook 都 exit 0；Bash `cat .env` 與 NotebookEdit `.env` 在專案層 exit 0。

## 非目標

- Glob 工具在專案層不攔（只列檔名、不讀內容）；全域層照常攔
- 變數展開、萬用字元路徑（`cat .e*`）、script 自行開檔：heuristic guard 的既有限制
- 不修改 `CLAUDE.base.md`（寫的是「等機密」，不需列舉）

## 驗收條件

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC1 | E-D1 的新檔名被兩支 hook 擋下；`.env.example`、`environment.py`、`kube/config.yaml` 等放行 | 自動：`tests/hooks/test_protect_files.py::test_blocks_new_patterns`、`test_new_patterns_no_false_positive`；`tests/test_guard_secrets.py::test_blocks_new_patterns`；`tests/test_guard_consistency.py::test_is_secret_agrees` | [x] |
| AC2 | Grep 以 `.env*`、`*.pem`、`*.{env,py}` 為 glob → 擋；`*`、`*.*`、`**/*.py`、`*.{py,ts}` → 放行；全域層的 Glob 工具同樣判斷 | 自動：`test_grep_glob_targeting_secrets_blocked`、`test_grep_ordinary_glob_allowed`、`tests/test_guard_secrets.py::test_glob_targeting_secrets_blocked`、`test_ordinary_glob_allowed` | [x] |
| AC3 | 專案層 Bash：`cat .env` → exit 2；`cat .env.example`、`git commit -m "rotate secrets"` → 放行；command 不是字串 → exit 2 | 自動：`test_bash_secret_blocked`、`test_bash_ordinary_allowed`、`test_bash_non_string_command_fails_closed` | [x] |
| AC4 | 兩支 hook 的模式、切詞（`TOKEN_SPLIT`）、一般範例、glob 判斷、指令判斷一致 | 自動：`tests/test_guard_consistency.py::test_patterns_match`、`test_glob_agrees`、`test_command_agrees` | [x] |
| AC5 | 產生的 `settings.json` 中 protect_files 的 matcher 為 `Bash\|Read\|Edit\|MultiEdit\|Write\|NotebookEdit\|Grep`；既有專案的舊 matcher 重新執行後被替換 | 自動：`tests/integration/test_cli.py::test_generated_settings_valid`、`test_existing_old_protect_matcher_upgraded` | [x] |
| AC6 | verify exit 0 | 自動：`uv run python scripts/verify.py verify` | [x] |
| AC7 | 真實 session（沒有安裝全域層）：請 Claude `cat .env` → 被擋 | 手動：M37（需要真實 Claude Code session） | [ ] |

## 設計

| # | 問題 | 決定 | 理由 |
|---|---|---|---|
| E-D1 | 新增模式 | `SECRET_NAMES` 加 `.envrc`、`.netrc`、`_netrc`、`.npmrc`、`.pypirc`、`.git-credentials`、`id_ecdsa`、`id_dsa`；`SECRET_SUFFIXES` 加 `.env`、`.tfvars`；`SECRET_DIR_PAIRS` 加 `(".kube", "config")`、`(".docker", "config.json")`；兩支 hook 同步 | `.npmrc` 常含 `_authToken`；誤擋比外洩容易處理，README 寫明取捨 |
| E-D2 | Bash 掃描 | `protect_files.py` 移植 `TOKEN_SPLIT`、`secret_in_command()`（含 `require_dir_separator`）；matcher 改為 `Bash\|Read\|Edit\|MultiEdit\|Write\|NotebookEdit\|Grep` | 後備層與全域層覆蓋範圍一致；hook 維持單檔 |
| E-D3 | 檢查欄位 | `protect_files.py` 檢查 `file_path`、`notebook_path`、`path`，以及 Grep 的 `glob` | 與全域層一致 |
| E-D4 | 萬用字元模式 | `glob_targets_secret(pattern)`：`{a,b}` 先展開；取最後一段，以 `fnmatch`（小寫）比對機密範例（`SECRET_NAMES`、`<prefix>x`、`x<suffix>`）；符合任一機密範例且不符合任何一般範例（`ORDINARY_NAMES`：`main.py`、`README.md`、`index.ts`、`src`）時視為機密 | `.env*`、`*.pem` 擋；`*`、`*.*`、`**/*.py` 不擋 |
| E-D5 | 一致性 | 兩邊實作相同；全域層對 Grep 的 `glob` 與 Glob 工具的 `pattern` 套用 `glob_targets_secret` | 一份意圖、兩份實作，由測試鎖住 |
| E-D6 | deny 規則 | user、core、根目錄 deny 新增 `.envrc`、`.netrc`、`.npmrc`、`.pypirc`、`.git-credentials`、`*.tfvars` 的 Read；`~/.kube/**`、`~/.docker/config.json` 只加在 user 與根目錄 | `test_project_deny_covers_user_secret_patterns` |
| E-D7 | 文字規則 | `ship-pr/SKILL.md` 第 3 步路徑清單補上新模式；`permission-policy.md` deny 說明同步 | 不改 `CLAUDE.base.md`，不需重產 golden |

### 與修訂計畫的差異

- **`{a,b}` 展開**：計畫的 E-D4 直接用 `fnmatch` 比對。ripgrep 的 glob 支援 `{a,b}`，`fnmatch` 不支援，`*.{env,py}` 會被當成字面字串而放行（漏擋）。改為先展開大括號；`{` `}` 不成對或展開超過 64 種時視為機密（往多擋的方向）
- 一般範例抽成共用常數 `ORDINARY_NAMES`，並加入 `test_patterns_match` 的 `SHARED`
- `test_patterns_match` 對編譯過的 regex 比對 `(pattern, flags)`
- 新增整合測試 `test_existing_old_protect_matcher_upgraded`：確認 Phase A 的合併會把舊 matcher 換成新 matcher（升級路徑）
- `permission-policy.md` 的 deny 說明同步新增項目（計畫未列）
- 手動驗證編號為 M37（M30–M36 已由 Phase B–D 使用）

### 已知限制

- glob 只判斷最後一段；資料夾部分用萬用字元（`**/.ss?/*`）不會被判斷為機密
- Bash 只看指令文字中的 token：`cat .e*`、`cat $F`、編碼過的路徑、script 內開檔不在範圍
- Grep 以 `*` 搜尋整個目錄時，檔案層級的保護依賴 permission `Read(...)` deny 規則
- `*.env` 的 deny 規則未加入（計畫 E-D6 未列）；由 hook 判斷

## 實作計畫

### CP1. 擴充模式（兩支 hook 同步）
- [x] 狀態
- 修改內容：`core/.claude/hooks/protect_files.py`、`user/hooks/guard_secrets.py` 的共用模式區塊
- 驗證：`uv run pytest tests/test_guard_consistency.py tests/hooks/test_protect_files.py tests/test_guard_secrets.py -q`
- 預期結果：通過
- 對應驗收條件：AC1

### CP2. `glob_targets_secret()` 與欄位檢查
- [x] 狀態
- 修改內容：兩支 hook 新增 `_expand_braces()`、`glob_targets_secret()`；`protect_files.py` 檢查 `notebook_path` 與 Grep 的 `glob`；`guard_secrets.py` 對 `glob` 與 Glob 的 `pattern` 套用
- 驗證：同 CP1
- 預期結果：`.env*`、`*.pem`、`**/.env`、`secrets/*` 擋；`*`、`*.*`、`**/*.py`、`src/**` 放行
- 對應驗收條件：AC2
- 依賴：CP1

### CP3. 專案層掃描 Bash
- [x] 狀態
- 修改內容：`protect_files.py` 的 Bash 分支；`core/.claude/settings.json` 的 matcher；`core/.claude/hooks/README.md`
- 驗證：`uv run pytest tests/hooks tests/integration/test_cli.py -q`
- 預期結果：通過
- 對應驗收條件：AC3、AC5
- 依賴：CP2

### CP4. 一致性測試、deny、升級說明
- [x] 狀態
- 修改內容：`tests/test_guard_consistency.py`；`user/settings.json`、`core/.claude/settings.json`、`.claude/settings.json` 的 deny；`core/.claude/skills/ship-pr/SKILL.md`；`core/docs/security/permission-policy.md`；`README.md`「升級既有專案」；`docs/testing/manual-verification.md` M37
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：exit 0
- 對應驗收條件：AC4、AC6
- 依賴：CP3
