# 技術棧 hook 範圍與權限

- 狀態：完成（自動驗收全數通過；AC6 待手動驗證 M35）
- 日期：2026-12-13
- 分支：`fix/stack-hook-and-permissions`
- 來源：`claude-starter-revision-plan.md` Phase C

## 背景與目標

1. `stacks/python-fastapi/hooks/ruff_format.py` 會格式化 Claude 編輯的任何 `.py` 檔，包括 `.claude/hooks/`、`.github/scripts/` 與專案外的檔案，與 `CLAUDE.stack.md`「`.claude/`、`.github/` 不套用專案的 ruff 設定」矛盾；`uv run` 可能觸發 `uv sync`；ruff 不在專案依賴中時每次編輯都 exit 2
2. `settings.stack.json` 的 `allow` 有 `Bash(uv run alembic upgrade:*)`（免詢問套用 migration）與 `Bash(uv run ruff:*)`（涵蓋 `ruff check --fix`、`ruff format` 等改檔指令）

## 非目標

- 既有專案的 allow 不會被自動移除（Phase A 的合併只做聯集），README「升級既有專案」說明手動處理
- 不修改 `CLAUDE.stack.md`（Quality Gate 指令沿用）

## 查證結果（2026-12-13，https://code.claude.com/docs/en/permissions）

- 「Rules are evaluated in order: deny, then ask, then allow. The first match in that order determines the outcome, and rule specificity doesn't change the order.」
- 「a matching ask rule prompts even when a more specific allow rule also matches the same call.」
- `Bash(x:*)` 等同 `Bash(x *)`，比對整條指令文字；`*` 可以涵蓋空白與後面的旗標。沒有 `*` 的規則只比對一條完全相同的指令
- `&&`、`;` 等串接的指令，每個子指令都要被允許才會免詢問；ask 規則也套用到每個子指令

修訂計畫的假設是「ask 可能優先於 allow」，並準備了備案：ask 放 `Bash(uv run ruff format:*)`、allow 放精確指令。查證後發現這個備案也不可行：`uv run ruff format --check app tests` 同樣符合 ask 的 `ruff format:*`，ask 一律優先，格式檢查每次都會詢問。經使用者同意，改用下方 C-D6。

## 驗收條件

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC1 | `.claude/`、`.github/`、`.venv`、`venv`、`node_modules`、`site-packages`、專案外（含 symlink 指向專案外）的 `.py`，或沒有專案目錄 → 不呼叫 uv / ruff，exit 0 | 自動：`tests/hooks/test_ruff_format.py::test_excluded_dirs_not_formatted`、`test_outside_project_not_formatted`、`test_symlink_out_of_project_not_formatted`、`test_no_project_dir_not_formatted` | [x] |
| AC2 | uv 回報 `Failed to spawn`（ruff 不在專案依賴中）→ exit 0 並附 `additionalContext`；其他失敗仍 exit 2 | 自動：`test_uv_failed_to_spawn_is_not_an_error`、`test_uv_other_failure_reported`、`test_ruff_failure_reported` | [x] |
| AC3 | `alembic upgrade` 不在 allow、在 ask | 自動：`tests/test_stack_rules.py::test_stack_allow_has_no_write_commands` | [x] |
| AC4 | `ruff check --fix` 在 ask；allow 中的 ruff 只有兩條精確檢查指令，與 Quality Gate 完全一致，且不被任何 ask 規則蓋到 | 自動：`test_stack_allow_has_no_write_commands`、`test_ask_does_not_cover_quality_gate_checks`、`test_ruff_allow_matches_quality_gate`、`tests/test_quality_gate.py::test_commands_allowed_by_stack_settings` | [x] |
| AC5 | verify exit 0 | 自動：`uv run python scripts/verify.py verify` | [x] |
| AC6 | 真實 session：Claude 編輯 `.claude/hooks/block_dangerous_bash.py` 後檔案沒有被 ruff 改動；`uv run alembic upgrade head` 與 `uv run ruff check --fix app tests` 出現權限詢問；`uv run ruff format --check app tests` 不詢問 | 手動：M35（需要真實 Claude Code session） | [ ] |

## 設計

| # | 問題 | 決定 |
|---|---|---|
| C-D1 | 格式化範圍 | 只處理專案目錄內的檔案；專案目錄依序取 `CLAUDE_PROJECT_DIR`、hook 輸入的 `cwd`，都沒有時不處理。先 `resolve()` 再用 `relative_to` 判斷（Python 3.9 沒有 `is_relative_to`） |
| C-D2 | 排除目錄 | 相對路徑任何一段是 `.claude`、`.github`、`.venv`、`venv`、`node_modules`、`site-packages` 時不處理 |
| C-D3 | uv 行為 | `uv run --quiet --no-sync ruff format <相對路徑>`，`cwd` 為專案目錄 |
| C-D4 | ruff 不在專案依賴中 | uv 非 0 且輸出含 `Failed to spawn`（不分大小寫）→ exit 0，`additionalContext` 告知未格式化；其他失敗維持 exit 2。只套用在 uv 路徑 |
| C-D5 | alembic upgrade | 從 `allow` 移到 `ask` |
| C-D6 | ruff 權限 | `allow` 只放 Quality Gate 的兩條精確指令：`Bash(uv run ruff format --check app tests)`、`Bash(uv run ruff check app tests)`；`ask` 只放 `Bash(uv run ruff check --fix:*)`；`ruff format`（改檔）不列任何規則，依預設模式詢問 |

### 已知限制

- `uv run ruff format app tests` 等改檔指令沒有 ask 規則：一般模式下因為沒有 allow 而詢問，但在會自動核准未列指令的模式（例如 auto mode、`bypassPermissions`）下不會被強制詢問。不能加 `Bash(uv run ruff format:*)` 到 ask，因為它會蓋到 `format --check`
- `uv run ruff check app tests --fix`（`--fix` 放在最後）不符合 `Bash(uv run ruff check --fix:*)`，也不符合精確的 allow，一般模式下會詢問，但同樣不受 ask 強制
- 精確 allow 只涵蓋 Quality Gate 的寫法（`app tests`）；檢查其他路徑會詢問
- 上述情況仍依靠 Quality Gate 的文字規則（「只在使用者同意或明確的修正流程中執行」）與 verifier 的禁止事項
- `uv run --no-sync` 不安裝依賴、不連網，但專案沒有 `.venv` 時仍會建立一個空的 `.venv`（已在 `.gitignore`）。2026-12-13 以 uv 0.13.8 實測；同時確認 ruff 不在依賴中時 uv 輸出 `error: Failed to spawn: ruff`，hook 以 exit 0 附 `additionalContext` 結束
- 權限規則只比對命令文字；`bash -c '…'` 等改寫形式不受規則限制（官方文件的已知限制）

### 與修訂計畫的差異

- C-D6 改用上述寫法（使用者選擇），理由見「查證結果」
- `tests/test_quality_gate.py::test_commands_allowed_by_stack_settings` 原本斷言 `Bash(uv run ruff:*)` 在 allow，與本規格的目標直接衝突。改寫為：Quality Gate 中每個非自動修正指令拆開 `&&` 後，每個子指令都要被 allow 涵蓋、且不被 ask 蓋到。斷言比原本更嚴格
- `ruff_format.py` 以相對於專案目錄的路徑呼叫 ruff（`cwd` 為專案目錄），既有測試的呼叫紀錄斷言不需修改
- 手動驗證編號為 M35（M29–M34 已由 Phase A、B 使用）

## 實作計畫

### CP1. `ruff_format.py` 範圍與 uv 行為
- [x] 狀態
- 修改內容：`stacks/python-fastapi/hooks/ruff_format.py` 新增 `project_dir()`、`project_relative()`、`not_formatted()`；`--no-sync`、`cwd`；C-D4
- 驗證：`uv run pytest tests/hooks/test_ruff_format.py -q`
- 預期結果：全部通過；`test_prefers_uv` 斷言更新為含 `--no-sync`
- 對應驗收條件：AC1、AC2

### CP2. 權限調整
- [x] 狀態
- 修改內容：`stacks/python-fastapi/settings.stack.json`；`stacks/python-fastapi/agents/migration-reviewer.md` 補上 `--sql` 會觸發詢問
- 驗證：`uv run pytest tests/test_stack_rules.py tests/test_skill_contracts.py -q`
- 預期結果：通過
- 對應驗收條件：AC3、AC4

### CP3. 測試、文件、整體驗收
- [x] 狀態
- 修改內容：`tests/test_stack_rules.py`、`tests/test_quality_gate.py`；`core/.claude/hooks/README.md`「ruff_format.py」；`README.md`「升級既有專案」；`docs/testing/manual-verification.md` M35
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：exit 0
- 對應驗收條件：AC5
