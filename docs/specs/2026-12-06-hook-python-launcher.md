# Hook 跨平台 Python 啟動器（run_hook.sh）

- 狀態：完成（自動驗收全數通過；AC12 待手動驗證 M25）
- 日期：2026-12-06
- 分支：`fix/hook-python-launcher`（完成後開 PR 合併到 main，不直接寫入 main）
- 來源：使用者回報在只有 `python3` 的 macOS 上出現 `PreToolUse:Bash hook failed: /bin/sh: python: command not found`

## 背景與目標

產生器依「執行產生器的機器」決定 hook 指令：Windows 寫 `python`，其他平台寫 `python3`（`src/claude_starter/cli.py` 的 `PYTHON_CMD`）。`settings.json` 會 commit 並在團隊間共用，所以在 Windows 產生的專案拿到 macOS（或反過來）就找不到直譯器。

更嚴重的是：找不到指令的 exit code 是 127，Claude Code 對 PreToolUse 只有 exit 2 才阻擋，其他非 0 都放行。也就是說，這個錯誤出現時，`block_dangerous_bash.py`、`protect_files.py` 兩個安全 hook 實際上**完全失效**。

目標：產生的 `settings.json` 與平台無關；安全 hook 在任何直譯器問題下都 fail-closed。

## 非目標

- 不自動修改已產生的專案（產生器不覆寫既有檔案）；改為在 hooks README 提供升級步驟
- 不支援沒有 POSIX `sh` 的環境（Claude Code 在 Windows 需要 Git Bash，hook 透過它執行；待 M25 實測）
- 不新增依賴（不使用 uv 等工具啟動 hook）

## 決策

| # | 問題 | 採用 | 理由 |
|---|---|---|---|
| D1 | 啟動方式 | `sh "$CLAUDE_PROJECT_DIR"/.claude/hooks/run_hook.sh <guard\|soft> <script.py>` | 指令在各平台一致，可安全 commit |
| D2 | 直譯器順序 | `CLAUDE_STARTER_PYTHON` → POSIX：`python3`、`python`；Windows（MINGW/MSYS/CYGWIN）：`py -3`、`python`、`python3` | Windows 的 `python3` 常是 Microsoft Store 假指令；`py` launcher 隨官方安裝程式提供 |
| D3 | 版本探測 | 除了 POSIX 的 `python3` 與 `CLAUDE_STARTER_PYTHON`，其他候選先確認是 Python ≥ 3.9 | 擋掉 Python 2 與 Store 假指令；常見路徑（macOS/Linux 的 python3）不多花一次啟動 |
| D4 | 異常 exit code | guard：腳本 exit 非 0/2、或找不到可用 Python → exit 2；soft：同樣情況 exit 0，訊息寫 stderr | 安全 hook fail-closed；格式化、通知不應卡住工作 |
| D5 | 換行 | `core/.claude/hooks/.gitattributes`：`*.sh text eol=lf`，隨 hooks 複製到產生的專案 | Windows `core.autocrlf` 會把 `.sh` 轉成 CRLF，`sh` 無法執行 |

## 驗收條件

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC1 | PATH 只有 `python3` → guard 執行 `block_dangerous_bash.py`：危險指令 exit 2、一般指令 exit 0 | 自動：`tests/hooks/test_run_hook.py` | [x] |
| AC2 | PATH 只有 `python`（Python 3）→ 正常執行 | 自動：同上 | [x] |
| AC3 | PATH 沒有任何 Python，或只有不合格的 `python`（Python 2 / 假指令）→ guard exit 2 且 stderr 說明如何修；soft exit 0 | 自動：同上 | [x] |
| AC4 | 腳本異常結束（exit 1）→ guard exit 2；soft exit 0 | 自動：同上 | [x] |
| AC5 | 設定 `CLAUDE_STARTER_PYTHON` → 優先使用 | 自動：同上 | [x] |
| AC6 | 第一個參數不是 guard / soft → exit 2 | 自動：同上 | [x] |
| AC7 | core 與 stacks 的 settings → 所有 hook 指令都走 `run_hook.sh`；PreToolUse 用 guard，其他事件用 soft；沒有直接呼叫 `python`/`python3` | 自動：`tests/test_template_structure.py` | [x] |
| AC8 | 產生器 → 不再依平台替換指令；產生的 settings 在任何平台都相同 | 自動：`tests/integration/test_cli.py` | [x] |
| AC9 | 產生的專案 → 含 `.claude/hooks/run_hook.sh` 與 `.claude/hooks/.gitattributes`（`*.sh text eol=lf`） | 自動：同上 | [x] |
| AC10 | hooks README → 說明啟動器、guard/soft、`CLAUDE_STARTER_PYTHON`、舊專案升級步驟；可選 hooks 範例改用 `run_hook.sh soft` | 自動：`tests/test_template_structure.py` | [x] |
| AC11 | `uv run python scripts/verify.py verify` → exit 0 | 自動：CI 同指令 | [x] |
| AC12 | Windows（Git Bash）上的 Claude Code → guard hook 能擋下 `git push --force`，一般指令放行 | 手動：需 Windows 環境（M25） | [ ] |

## Checkpoints

1. 規格
2. `run_hook.sh` + `.gitattributes` + 測試
3. settings 模板、產生器、文件 + 測試
4. 驗收
