# SessionStart / Notification Hooks（Phase 6 / P2，可選）

- 狀態：完成（自動驗收全數通過；M19、M20 待手動）。原狀態：已確認（使用者預先授權：無需確認者直接執行，需確認者採建議預設並記錄）
- 日期：2026-11-29
- 來源：`docs/requirements/improvement-spec.md` §12

## 背景與目標

長任務跨多個 session 時，新 session 不知道目前分支、有沒有未提交的修改、有沒有進度檔；等待權限確認時使用者可能沒注意到終端機。

目標：提供兩個**可選、預設不啟用**的 hook：
- `session_start.py`：新 session 開始時輸出 ≤ 5 行的狀態提示（branch、未提交檔案數、是否有 `docs/progress.md`），不讀檔案內容、不寫入任何東西
- `notify.py`：Claude 等待確認或回覆時發出 OS 通知；只顯示固定文字，不含任務內容；平台不支援時靜默略過

## 非目標

- 不預設註冊這兩個 hook（使用者以 `settings.local.json` 個人啟用）
- 不自動讀取 `docs/progress.md` 或 `progress-archive.md` 的內容
- 不支援第三方通知服務（Slack、push 服務）
- Windows 不提供通知實作（靜默略過，文件說明）

## 官方來源查證（code.claude.com/docs/en/hooks，2026-11-29）

| 事實 | 確認程度 |
|---|---|
| SessionStart matcher：`startup`、`resume`、`clear`、`compact`、`fork`；stdin 有 `source` | 原文 |
| SessionStart 的 plain-text stdout 會加進 Claude 的 context；不能阻擋 | 原文 |
| hook 的 stdout / additionalContext 上限 10,000 字元 | 原文 |
| Notification matcher 含 `permission_prompt`、`idle_prompt` 等；exit code 與 stderr 被忽略；無 decision control | 原文 |
| Notification stdin 有 `message`、`title`、`notification_type` | 摘要（本設計只用 `notification_type`，且不依賴它存在） |
| 各層 settings 的 hooks 會合併（local 的 hooks 加在 project 之外）；`disableAllHooks: true` 停用全部 hooks | 原文 |

## 決策（預設採用並記錄）

| # | 問題 | 採用 | 理由 |
|---|---|---|---|
| P6-D1 | 預設啟用與否 | 不啟用；hooks README 提供 `settings.local.json` 範例 | 改進規格 §12：可選、不增加 context；與 sandbox 同樣採 opt-in |
| P6-D2 | SessionStart matcher | `startup\|resume\|clear\|compact` | compact 後重新提示狀態有用；`fork` 沿用原 session 狀態，不需要 |
| P6-D3 | git 呼叫方式 | `git --no-optional-locks`，timeout 5 秒 | 一般 `git status` 可能刷新並寫入 `.git/index`；本 hook 不可改動任何狀態 |
| P6-D4 | 通知內容 | 依 `notification_type` 顯示固定文字，不使用 `message` / `title` | `message` 可能含任務內容；改進規格 §12.3 不傳送敏感內容 |
| P6-D5 | 測試用平台覆寫 | 環境變數 `CLAUDE_STARTER_NOTIFY_PLATFORM` | 子程序無法改 `sys.platform`；CI 在 ubuntu / windows 上也要能測 macOS 分支 |

## 驗收條件

### A. session_start.py

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC1 | git repo、branch `feat/x`、2 個未提交檔案、有 `docs/progress.md` → 執行 hook → exit 0，stdout 恰好 3 行，含 `feat/x`、`2`、`docs/progress.md` | 自動：`tests/hooks/test_session_start.py::test_reports_state` | [x] |
| AC2 | 同上 → stdout 不含任何未提交檔案的檔名 | 自動：`test_session_start.py::test_no_file_names` | [x] |
| AC3 | 任意情境 → stdout 行數 ≤ 5，字元數 ≤ 500 | 自動：`test_session_start.py::test_output_small`（parametrize 3 種情境） | [x] |
| AC4 | 執行前後 → 工作區檔案與 `.git/index` 的 bytes 完全相同 | 自動：`test_session_start.py::test_no_writes` | [x] |
| AC5 | 沒有 `docs/progress.md` → stdout 不提 progress | 自動：`test_session_start.py::test_no_progress_hint_without_file` | [x] |
| AC6 | 不是 git repo → exit 0，stdout 不含 branch 行 | 自動：`test_session_start.py::test_not_git_repo` | [x] |
| AC7 | PATH 中沒有 git → exit 0，不丟例外（stderr 為空） | 自動：`test_session_start.py::test_git_missing` | [x] |
| AC8 | stdin 非 JSON → exit 0 | 自動：`test_session_start.py::test_malformed_input` | [x] |
| AC9 | 原始碼 → 不呼叫 `open(` 寫入、不讀 progress 檔內容（只檢查存在） | 自動：`test_session_start.py::test_source_does_not_read_progress` | [x] |

### B. notify.py

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC10 | 平台 darwin、PATH 有假 `osascript`、`notification_type=permission_prompt` → 假 osascript 被呼叫 1 次，參數含 `Claude Code 需要你的確認` | 自動：`tests/hooks/test_notify.py::test_macos_permission_prompt` | [x] |
| AC11 | `notification_type=idle_prompt` → 參數含 `Claude Code 等待你的回覆` | 自動：`test_notify.py::test_idle_prompt_text` | [x] |
| AC12 | stdin `message` 為 `secret-task-xyz`、`title` 為 `secret-title` → 通知參數不含這兩個字串 | 自動：`test_notify.py::test_message_content_not_forwarded` | [x] |
| AC13 | 平台 linux、PATH 有假 `notify-send` → 被呼叫，參數含固定文字 | 自動：`test_notify.py::test_linux_notify_send` | [x] |
| AC14 | 平台 win32 → 不呼叫任何程式，exit 0 | 自動：`test_notify.py::test_unsupported_platform_noop` | [x] |
| AC15 | 平台 darwin 但 PATH 沒有 osascript → exit 0 | 自動：`test_notify.py::test_tool_missing_noop` | [x] |
| AC16 | 假通知程式 exit 1 或 sleep 超過 timeout → hook exit 0，在 10 秒內結束 | 自動：`test_notify.py::test_tool_failure_ignored`（2 case，timeout 以環境變數縮短） | [x] |
| AC17 | stdin 非 JSON 或缺 `notification_type` → exit 0；缺欄位時顯示 `Claude Code 通知` | 自動：`test_notify.py::test_malformed_and_missing_type` | [x] |

### C. 可選啟用

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC18 | 預設產生的 `.claude/settings.json` → 沒有 `SessionStart`、`Notification` event | 自動：`tests/integration/test_cli.py::test_generated_settings_valid` | [x] |
| AC19 | 產生的專案 → `.claude/hooks/session_start.py`、`notify.py` 存在且（POSIX）可執行 | 自動：`test_cli.py::test_apply_default_stack_real_templates`、`test_hooks_executable` | [x] |
| AC20 | hooks README 的「可選 hooks」段落 → 有可解析的 JSON 範例，event 為 `SessionStart` 與 `Notification`，command 指向的檔案存在於 `core/.claude/hooks/` | 自動：`tests/test_template_structure.py::test_optional_hooks_example` | [x] |
| AC21 | hooks README → 說明啟用位置（`.claude/settings.local.json`）、停用方式（移除該段或 `disableAllHooks`）、Windows 不支援通知、通知不含任務內容 | 自動：`test_template_structure.py::test_optional_hooks_docs` | [x] |
| AC22 | 真實 session：依範例啟用 → 新開 session → Claude 的第一個回覆前 context 中有 branch 提示（請 Claude 說出目前 branch，不執行任何工具即能回答） | 手動：M19 | 待手動（M19） |
| AC23 | 真實 session（macOS）：啟用 Notification → 觸發需要權限確認的工具 → 出現系統通知，內容為固定文字 | 手動：M20 | 待手動（M20） |

## 設計

```python
# session_start.py 輸出（最多 3 行）
Git branch：feat/x
未提交的檔案：2 個
有 docs/progress.md：長任務請先讀取（/progress 更新）
```

- `git --no-optional-locks rev-parse --abbrev-ref HEAD`、`git --no-optional-locks status --porcelain`，cwd 為 `$CLAUDE_PROJECT_DIR`（沒有時用目前目錄），timeout 5 秒；任何錯誤只略過該行
- 只用 `Path.is_file()` 判斷 progress 檔存在

```python
# notify.py
TEXT = {"permission_prompt": "Claude Code 需要你的確認", "idle_prompt": "Claude Code 等待你的回覆"}
# 其他或缺少 → "Claude Code 通知"
# darwin: osascript -e 'display notification "<text>" with title "Claude Code"'
# linux:  notify-send "Claude Code" "<text>"
# 其他平台或找不到工具：不做事
```

可選設定（放 `.claude/settings.local.json`）：

```json
{
  "hooks": {
    "SessionStart": [
      {"matcher": "startup|resume|clear|compact",
       "hooks": [{"type": "command", "command": "python3 -X utf8 \"$CLAUDE_PROJECT_DIR\"/.claude/hooks/session_start.py", "timeout": 10}]}
    ],
    "Notification": [
      {"matcher": "permission_prompt|idle_prompt",
       "hooks": [{"type": "command", "command": "python3 -X utf8 \"$CLAUDE_PROJECT_DIR\"/.claude/hooks/notify.py", "timeout": 10}]}
    ]
  }
}
```

## 風險與待確認

| 風險 | 緩解 |
|---|---|
| SessionStart 每次增加 context | 最多 3 行、≤ 500 字元（AC3）；預設不啟用 |
| `git status` 寫入 `.git/index` | `--no-optional-locks`（AC4 測試 bytes 不變） |
| 通知洩漏任務內容 | 只用固定文字（AC12） |
| 平台差異 | 只支援 macOS / Linux，其他靜默略過並寫入文件 |
| Notification stdin 欄位僅摘要來源 | 只讀 `notification_type`，缺少時使用預設文字（AC17） |

## 實作計畫

分支：`feat/optional-session-hooks`。

### CP1. session_start.py
- [x] 狀態（實作前 7 failed → 12 passed；verify PASS）
- 修改內容：`tests/hooks/test_session_start.py`（AC1–AC9）→ `core/.claude/hooks/session_start.py`
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：實作前 failed；實作後 exit 0
- 對應驗收條件：AC1–AC9
- 依賴：無

### CP2. notify.py
- [x] 狀態（實作前 8 failed → 9 passed；verify PASS）
- 修改內容：`tests/hooks/test_notify.py`（AC10–AC17）→ `core/.claude/hooks/notify.py`
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：實作前 failed；實作後 exit 0（假執行檔測試 Windows skip）
- 對應驗收條件：AC10–AC17
- 依賴：CP1

### CP3. 可選啟用文件與結構檢查
- [x] 狀態（verify PASS；AC22/23 → M19/M20）
- 修改內容：hooks README「可選 hooks」段落；`test_template_structure.py`（AC20、AC21）、`test_cli.py`（AC18、AC19）；手動 M19、M20
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：exit 0
- 對應驗收條件：AC18–AC21；AC22、AC23 記錄為手動
- 依賴：CP2

### CP4. 整體驗收
- [x] 狀態（verify 4 PASS（3.15、3.9）；smoke exit 0，settings 無新 event、hooks 可執行；全套 362 passed + 5 xfailed）
- 驗證：`uv run python scripts/verify.py verify`；smoke 套用後確認 settings 無新 event、兩個 hook 檔存在
- 預期結果：4 PASS、exit 0
- 對應驗收條件：全部
