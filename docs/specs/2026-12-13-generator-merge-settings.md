# 產生器正確合併既有專案

- 狀態：完成（自動驗收全數通過；AC9 待手動驗證 M29）
- 日期：2026-12-13
- 分支：`fix/generator-merge-settings`
- 來源：`claude-starter-revision-plan.md` Phase A

## 背景與目標

1. 目標專案已有 `.claude/settings.json` 時，`apply()` 只印「略過（已存在）」，但 `copy_tree(CORE, …)` 仍會複製 `block_dangerous_bash.py`、`protect_files.py`：hook 有複製、沒註冊，deny 規則也沒加進去，安全 hook 靜默失效，違反「複製到專案的 hook 一定要註冊」
2. 加 `--force` 時整份覆寫使用者的 `settings.json`，原本的 allow / deny / 其他設定消失
3. `copy_tree()` 沒有排除 `.DS_Store`、`Thumbs.db`、`desktop.ini`
4. `--stack ../xxx` 可以指到 `stacks/` 以外的資料夾

目標：既有 `settings.json` 一律合併，寫入前驗證，結束前檢查「複製就要註冊」的不變式。

## 非目標

- 既有 `CLAUDE.md` 的自動合併（人寫的內容，只加提示）
- `settings.local.json` 的舊格式 hook 替換（只在 `--with-*` 時合併選用 hook，行為不變）
- 升級機制（版本記錄、`--diff`），見修訂計畫第 2 節

## 驗收條件

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC1 | 既有 `settings.json` 只有 `allow: ["Bash(make:*)"]` → 執行 `claude-starter` → 兩支安全 hook 已註冊，`Bash(make:*)` 保留，exit 0 | 自動：`tests/integration/test_cli.py::test_existing_settings_registers_hooks` | [x] |
| AC2 | 既有 settings 是不合法 JSON（或不是 object、`hooks` 不是 object）→ 執行 → exit 1，沒有寫入任何檔案 | 自動：`tests/integration/test_cli.py::test_invalid_existing_settings_aborts` | [x] |
| AC3 | `--force` + 既有 allow → allow 保留 | 自動：`tests/integration/test_cli.py::test_force_keeps_existing_permissions` | [x] |
| AC4 | 舊格式 hook 指令，或同一個 hook 項目但 matcher 與模板不同 → 移除舊項目、以模板的指令與 matcher 註冊，同一支腳本只註冊一次；同 entry 中使用者自己的 hook 保留 | 自動：`tests/unit/test_merge_settings.py::test_old_hook_format_replaced`、`test_same_hook_new_matcher_moved`、`test_new_matcher_user_hook_in_old_entry_kept`、`test_user_hook_in_same_entry_kept`、`tests/integration/test_cli.py::test_existing_old_format_hooks_replaced` | [x] |
| AC5 | 同一個目標執行兩次 → 第二次沒有任何檔案變更；`[my_hook, 模板 hook]` 混在同一個 entry 時合併兩次結果相同 | 自動：`tests/integration/test_cli.py::test_reapply_idempotent`、`test_existing_settings_reapply_idempotent`、`tests/unit/test_merge_settings.py::test_mixed_entry_idempotent`、`test_merge_into_existing_idempotent` | [x] |
| AC6 | 模板中的 `.DS_Store` → 不會出現在目標 | 自動：`tests/integration/test_cli.py::test_junk_files_not_copied` | [x] |
| AC7 | `--stack ../core` → exit 1 | 自動：`tests/integration/test_cli.py::test_stack_path_traversal_rejected` | [x] |
| AC8 | verify exit 0 | 自動：`uv run python scripts/verify.py verify` | [x] |
| AC9 | 真實 session：在已有 `.claude/settings.json` 的專案執行 `claude-starter`，開 Claude Code 執行 `/hooks` → 看得到兩支安全 hook | 手動：M29（需要真實 Claude Code session） | [ ] |

## 設計

| # | 問題 | 決定 | 理由 |
|---|---|---|---|
| A-D1 | 既有 `settings.json` | 一律合併，不論有沒有 `--force` | 安全 hook 一定要註冊；`--force` 不應刪除使用者的權限設定 |
| A-D2 | permissions 合併 | 各清單取聯集，保持既有順序，模板新增的項目接在後面；純量（例如 `defaultMode`）保留既有值 | 與 `merge_settings()` 的清單行為相同 |
| A-D3 | 非 permissions / hooks 的鍵 | 既有設定沒有才加入 | 避免覆寫使用者的 model、env |
| A-D4 | 同一支 hook 的舊註冊 | 引用 `.claude/hooks/<script>`（`<script>` 是模板會註冊的腳本）、且與模板同 event / matcher 的項目不同時，只移除該 hook 項目；`hooks` 清空的 entry、entry 清空的 event 一併移除 | 舊指令 `python3 -X utf8 …` 不移除會重複執行 |
| A-D5 | 既有檔案不合法 | 寫入任何檔案前檢查；不合法就印錯誤到 stderr、exit 1 | 避免「hook 已複製、未註冊」的半套狀態 |
| A-D6 | 結果沒有變化 | 不寫檔，印「已是最新」 | 重複執行結果相同 |
| A-D7 | 安全網 | 結束前檢查 `.claude/hooks/*.py` 中模板會註冊的腳本，都被 `settings.json` 或 `settings.local.json` 引用；否則 stderr 警告、exit 1 | 守住「複製就要註冊」 |
| A-D8 | 系統雜物 | `copy_tree()` 略過 `JUNK_NAMES` | — |
| A-D9 | `--stack` 驗證 | 只接受 `available_stacks()` 的名稱 | 防止路徑跳出 `stacks/` |
| A-D10 | 既有 `CLAUDE.md` | 不覆寫；「略過」後加印提示，指向 README「升級既有專案」 | 人寫的內容不自動合併 |

### 與修訂計畫的差異

- 計畫寫 `merge_into_existing()` 先移除舊項目、再呼叫 `merge_settings()` 處理 hooks 聯集。`merge_settings()` 以整個 entry 比對去重，既有 entry 若同時含模板 hook 與使用者 hook，會再加入一次模板 entry，造成重複註冊。改為以「event + matcher + hook 項目」去重，並保留已與模板相同的項目不移除，重複執行時順序不變（冪等）
- 「舊註冊」的判斷是 (event, matcher, hook 項目) 不在模板中：指令相同但 matcher 不同也算舊註冊，會移到模板的 matcher。Phase E 擴大 `protect_files.py` 的 matcher 時，既有專案重跑即可升級
- A-D5 另外涵蓋 `permissions` / `hooks` 不是 object（例如 `{"hooks": []}`）：否則合併時才出錯，會留下 hook 已複製、未註冊的狀態
- `tests/unit/test_merge_settings.py` 已存在，新測試加在檔案後段；既有測試未修改（只新增 `import json`）

## 實作計畫

### CP1. `merge_into_existing()` 與 `hook_scripts()`
- [x] 狀態
- 修改內容：`src/claude_starter/cli.py`
- 驗證：`uv run pytest tests/unit/test_merge_settings.py -q`
- 預期結果：全部通過
- 對應驗收條件：AC4、AC5

### CP2. `apply()` 改用合併，寫入前驗證
- [x] 狀態
- 修改內容：`src/claude_starter/cli.py` 的 `apply()`、`read_settings()`、`write_json()`；修改 `test_no_overwrite_by_default` 的斷言
- 驗證：`uv run pytest tests/integration/test_cli.py -q`
- 預期結果：全部通過
- 對應驗收條件：AC1、AC2、AC3、AC5
- 依賴：CP1

### CP3. 安全網
- [x] 狀態
- 修改內容：`apply()` 結尾
- 驗證：`tests/integration/test_cli.py::test_unregistered_hook_fails`（monkeypatch 合併結果少掉 hook）
- 預期結果：exit 1 且 stderr 有警告；一般路徑 exit 0
- 依賴：CP2

### CP4. 雜物過濾與 `--stack` 驗證
- [x] 狀態
- 修改內容：`copy_tree()` 的 `JUNK_NAMES`；`apply()` 開頭改用 `available_stacks()`
- 驗證：`uv run pytest tests/unit/test_copy_tree.py tests/integration/test_cli.py -q`
- 預期結果：全部通過
- 對應驗收條件：AC6、AC7

### CP5. 文件同步與整體驗收
- [x] 狀態
- 修改內容：`README.md`「會做哪些事」第 4 點與「升級既有專案」；`core/.claude/hooks/README.md`「舊專案升級」第 2 步
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：exit 0
- 對應驗收條件：AC8
