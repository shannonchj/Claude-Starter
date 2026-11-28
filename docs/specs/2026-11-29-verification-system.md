# Verification System（Phase 2 / P1）

- 狀態：完成（自動驗收全數通過；M10、M11 待手動）。原狀態：已確認（使用者預先授權：無需確認者直接執行，需確認者採建議預設並記錄於下方決策表）
- 日期：2026-11-29
- 來源：`docs/requirements/improvement-spec.md` §5、§6、§14；`docs/specs/2026-11-29-template-hardening.md` Phase 2 roadmap
- 前置：Phase 1（template hardening）已完成

## 背景與目標

Phase 1 建立了 pytest 與 CI，但：

- Starter 自身沒有 lint / format 檢查，也沒有「一個指令跑完全部檢查」的入口；CI、README、各 skill 各自寫指令。
- 使用者專案的檢查指令散在 CLAUDE.md「環境與指令」的測試 / Lint / 型別三行，`/review`、`/ship`、test-writer 各自以不同說法引用；python-fastapi 的 Lint 指令把 `ruff check --fix`（會改程式）與檢查混在一起。
- 「測試是否真的跑過」完全靠實作者自我回報，沒有獨立的驗證角色。

目標：

1. Starter 自身：`scripts/verify.py` 作為唯一的 Quality Gate 入口（test / lint / format-check / validate-template / verify），CI 只呼叫它。
2. 使用者專案：CLAUDE.md 新增 `## Quality Gate` 段落作為 Core 與 Stack 之間的介面；Core 只放佔位，Stack 以同名段落提供實際指令；skills / agents 一律引用這一段。
3. 新增唯讀的 verifier agent：執行 Quality Gate、以證據回報 PASS / FAIL / BLOCKED / NOT RUN。

## 非目標

- 不為 Starter 加 type check（程式碼未全面型別註記；明確標示「不適用」而非靜默略過）
- 不做 Architect / Security Reviewer（Phase 3）
- 不讓 Generator 程式化讀取 Quality Gate 設定檔（改進規格 §14.3：避免為單一 Stack 過度設計）
- 不更動 python-fastapi 以外的 stack（目前只有 `_template`，只更新其佔位）

## 決策（預設採用並記錄）

| # | 問題 | 採用 | 理由 |
|---|---|---|---|
| P2-D1 | Starter 的 verify 入口形式 | `scripts/verify.py`（純 Python，`uv run python scripts/verify.py <task>`） | Makefile 在 Windows 需另裝 make；不新增 task runner 依賴 |
| P2-D2 | 新增 dev 依賴 `ruff` | 加入 `[dependency-groups].dev`，`line-length = 100`、`target-version = "py39"`，lint 用 ruff 預設規則集 | 改進規格 §5.2 要求 lint/format；ruff 已是 python-fastapi stack 的工具；只影響 dev，不影響 runtime |
| P2-D3 | 首次導入 formatter 產生的格式 diff | 獨立一個 `style:` commit，不混入功能變更 | review 時可略過純格式 commit |
| P2-D4 | Quality Gate 介面 | CLAUDE.base.md 新增 `## Quality Gate`（佔位），stack 用同名段落取代；「環境與指令」移除測試 / Lint / 型別三行 | 沿用既有同名段落取代機制，不新增設定格式 |
| P2-D5 | verifier 的呼叫時機 | `/review` 第 4 步與 CLAUDE.md「工作方式」的完成前檢查改為交給 verifier；`/ship` 仍自己跑 Quality Gate（需要結果決定是否繼續） | 避免每個小改動都啟動 subagent |

## 驗收條件

### A. Starter 的 verify 指令

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC1 | repo 現況、`VERIFY_SKIP=test` → `verify.py verify` → exit 0，format-check / lint / validate-template 各一行 `PASS`，test 一行 `NOT RUN`，並有一行 `type-check: NOT CONFIGURED` | 自動：`tests/test_verify_script.py::test_verify_all_pass_on_repo`（完整含 test 的執行由 CP2、CP8 的驗證指令與 CI 涵蓋） | [x] |
| AC2 | `verify.py lint` 且某檔有 unused import → exit 1，輸出含該檔名與 `FAIL` | 自動：`test_verify_script.py::test_lint_failure_reported`（在 tmp 複製一份最小 repo 結構執行） | [x] |
| AC3 | `verify.py format-check` 且某檔未格式化 → exit 1，輸出含 `FAIL`，檔案內容不被修改 | 自動：`test_verify_script.py::test_format_check_does_not_modify` | [x] |
| AC4 | PATH 中找不到 ruff 與 uv → `verify.py lint` → exit 1，輸出含 `缺少工具` 與 `FAIL`（不是 PASS、不是 SKIP） | 自動：`test_verify_script.py::test_missing_tool_fails` | [x] |
| AC5 | `verify.py verify` 中途某 task 失敗 → 其餘 task 仍執行，最後摘要列出每個 task 狀態，exit 1 | 自動：`test_verify_script.py::test_verify_continues_and_summarizes` | [x] |
| AC6 | `verify.py nope` → exit 2，輸出列出可用 task 名稱 | 自動：`test_verify_script.py::test_unknown_task` | [x] |
| AC7 | `verify.py validate-template` → 只執行模板結構與 skill contract 測試，exit 0 | 自動：`test_verify_script.py::test_validate_template_scope` | [x] |
| AC8 | 整個 repo → `uv run ruff check .` 與 `uv run ruff format --check .` → 皆 exit 0 | 自動：AC1 涵蓋；另手動於 CP2 記錄輸出 | [x] |
| AC9 | `.github/workflows/ci.yml` → 測試步驟為 `uv run python scripts/verify.py verify`，不再直接呼叫 pytest | 自動：`tests/test_ci_config.py::test_runs_verify` | [x] |
| AC10 | `pyproject.toml` → `dependency-groups.dev` 含 `ruff`，`project.dependencies` 仍為 `[]` | 自動：`tests/test_packaging.py::test_dev_tools` | [x] |
| AC11 | README「開發 Starter 本身」→ 列出 5 個 task 名稱，且指令與 `verify.py` 的 task 清單一致 | 自動：`test_verify_script.py::test_readme_lists_tasks` | [x] |

### B. 使用者專案的 Quality Gate 介面

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC12 | `core/CLAUDE.base.md` → 有 `## Quality Gate`，含 `Format check`、`Lint`、`Lint 自動修正`、`型別`、`單元測試`、`整合測試`、`完整驗證` 七個項目佔位；「環境與指令」不再有 `測試：`、`Lint：`、`型別：` 行 | 自動：`tests/test_quality_gate.py::test_base_has_placeholders` | [x] |
| AC13 | 套用 python-fastapi → 產生的 CLAUDE.md `## Quality Gate` 段落不含 `<` 佔位符，七項皆有指令 | 自動：`test_quality_gate.py::test_python_fastapi_fills_all` | [x] |
| AC14 | 同上 → `Lint：` 那一行不含 `--fix`；`--fix` 只出現在 `Lint 自動修正` 那一行 | 自動：`test_quality_gate.py::test_lint_separated_from_autofix` | [x] |
| AC15 | 同上 → `完整驗證` 依序包含 format check、lint、型別、測試四個指令，且不含 `--fix` | 自動：`test_quality_gate.py::test_full_verification_composition` | [x] |
| AC16 | python-fastapi Quality Gate → 用到的工具（ruff、mypy、pytest）都已出現在 `settings.stack.json` 的 allow 規則前綴中 | 自動：`test_quality_gate.py::test_commands_allowed_by_stack_settings` | [x] |
| AC17 | `core/CLAUDE.base.md`、`core/.claude/skills/**`、`core/.claude/agents/**` → 不含 `uv run`、`ruff`、`mypy`、`pytest` 字串 | 自動：`test_quality_gate.py::test_core_has_no_python_commands` | [x] |
| AC18 | `/review`、`/ship`、test-writer、verifier、CLAUDE.base「工作方式」→ 都以「Quality Gate」引用檢查指令，不再引用「環境與指令」中的測試 / lint | 自動：`test_quality_gate.py::test_references_use_quality_gate` | [x] |
| AC19 | `core/CLAUDE.base.md`「工作方式」與套用 python-fastapi 後的 CLAUDE.md → 都含「缺少工具或指令仍是佔位時回報 BLOCKED，不可略過或視為通過」（放在「工作方式」而非 Quality Gate 段落，因為 stack 同名段落會整段取代） | 自動：`test_quality_gate.py::test_missing_tool_rule` | [x] |
| AC20 | `stacks/_template/CLAUDE.stack.md` → 有 `## Quality Gate` 段落佔位，七項與 base 相同 | 自動：`test_quality_gate.py::test_stack_template_matches_base` | [x] |

### C. Verifier agent

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC21 | `core/.claude/agents/verifier.md` → frontmatter `name: verifier`、`tools` 不含 `Edit`、`Write`、`MultiEdit`、`NotebookEdit` | 自動：`tests/test_agents.py::test_verifier_read_only_tools` | [x] |
| AC22 | 同檔 → 輸出格式含 `## Verification Summary`、`## Commands Executed`、`## Acceptance Criteria`、`## Failures`、`## Not Verified`、`## Risks` 六段 | 自動：`test_agents.py::test_verifier_output_contract` | [x] |
| AC23 | 同檔 → `Status` 只允許 `PASS / FAIL / BLOCKED / NOT RUN` 四種，且寫明「沒有 exit code 0 的執行證據不可標 PASS」 | 自動：`test_agents.py::test_verifier_status_rules` | [x] |
| AC24 | 同檔 → 明列禁止：修改檔案、執行 `--fix` 或任何自動修正、外部寫入操作 | 自動：`test_agents.py::test_verifier_restrictions` | [x] |
| AC25 | 產生的專案 → `.claude/agents/verifier.md` 存在 | 自動：`tests/integration/test_cli.py::test_apply_default_stack_real_templates`（REAL_FILES 加入） | [x] |
| AC26 | 真實 session：專案有一個失敗的測試 → 請 Claude 交給 verifier 驗證 → 回報 `Status: FAIL`，`Commands Executed` 含該測試指令與非 0 exit code，未修改任何檔案（`git status` 前後相同） | 手動：需真實 Claude Code session（記錄為 M10） | 待手動（M10） |
| AC27 | 真實 session：Quality Gate 仍是 `<指令>` 佔位 → verifier → `Status: BLOCKED`，`Not Verified` 列出原因 | 手動：M11 | 待手動（M11） |

## 設計

### `scripts/verify.py`

```text
uv run python scripts/verify.py <task>
  test               pytest（tests/）
  lint               ruff check .
  format-check       ruff format --check .
  validate-template  pytest tests/test_template_structure.py tests/test_skill_contracts.py tests/test_quality_gate.py tests/test_agents.py
  verify             依序執行 format-check、lint、validate-template、test；最後印摘要
```

- 每個 task 印一行 `<task>: PASS|FAIL (exit N)`；`verify` 額外印 `type-check: NOT CONFIGURED（Starter 未設定型別檢查）`。
- 工具解析：`sys.executable -m pytest`；ruff 優先 `shutil.which("ruff")`（`uv run` 下在 venv PATH 中），找不到時 FAIL 並印 `缺少工具：ruff（執行 uv sync --group dev）`。
- `verify` 不在第一個失敗時停止，全部跑完後 exit 1（任一 FAIL）或 0。
- 測試 verify.py 本身時，以環境變數 `VERIFY_SKIP=test` 排除 `test` task，避免 pytest 內再跑完整 pytest 造成遞迴；摘要中被排除的 task 顯示 `NOT RUN (VERIFY_SKIP)`，**不顯示 PASS**。

### CLAUDE.md `## Quality Gate`（base 佔位）

```md
## Quality Gate
檢查指令的唯一來源；`/review`、`/ship`、verifier、test-writer 都依這裡執行。缺少工具或指令仍是佔位時回報 BLOCKED，不可略過或視為通過。
- Format check：`<format check command>`
- Lint：`<lint command>`（只檢查，不修改）
- Lint 自動修正：`<lint fix command>`（會修改程式碼，只在使用者同意或明確修正流程中執行）
- 型別：`<type check command>`
- 單元測試：`<unit test command>`（單一：`<single test command>`）
- 整合測試：`<integration test command>`（需要的外部資源，例如本地 DB）
- 完整驗證：`<full verification command>`
```

python-fastapi：

| 項目 | 指令 |
|---|---|
| Format check | `uv run ruff format --check .` |
| Lint | `uv run ruff check .` |
| Lint 自動修正 | `uv run ruff check --fix . && uv run ruff format .` |
| 型別 | `uv run mypy app` |
| 單元測試 | `uv run pytest -x -q`（單一：`uv run pytest tests/path/test_x.py -q`） |
| 整合測試 | `docker compose up -d db` 後 `uv run pytest -q`（使用獨立 test DB） |
| 完整驗證 | `uv run ruff format --check . && uv run ruff check . && uv run mypy app && uv run pytest -q` |

缺少工具提示：stack 段落補一行「pytest、mypy、ruff 需在專案 dev 依賴中；`uv run` 找不到時回報 BLOCKED 並建議 `uv add --dev <tool>`（需先詢問使用者）」。

### verifier agent

```md
---
name: verifier
description: 驗證員。實作完成後執行 CLAUDE.md「Quality Gate」，以實際執行證據回報 PASS / FAIL / BLOCKED / NOT RUN，並對照驗收條件。不修改任何檔案。
tools: Read, Grep, Glob, Bash
---
```

本文：流程（讀 Quality Gate → 逐項執行並記錄 command / exit code / 摘要 → 對照 spec 的 AC → 回報）、狀態規則、禁止事項、輸出格式（改進規格 §6.4 原樣）。

### 檔案清單

| 檔案 | 動作 | 目的 |
|---|---|---|
| `pyproject.toml`、`uv.lock` | 改 | ruff dev 依賴、`[tool.ruff]` |
| 全 repo `*.py` | 改（純格式） | 首次 ruff format / lint 修正（P2-D3） |
| `scripts/verify.py` | 新增 | Starter Quality Gate 入口 |
| `tests/test_verify_script.py`、`tests/test_quality_gate.py`、`tests/test_agents.py` | 新增 | AC 自動驗證 |
| `tests/test_ci_config.py`、`tests/test_packaging.py`、`tests/integration/test_cli.py` | 改 | 補 assertion |
| `.github/workflows/ci.yml`、`README.md` | 改 | 改用 verify |
| `core/CLAUDE.base.md`、`stacks/_template/CLAUDE.stack.md`、`stacks/python-fastapi/CLAUDE.stack.md` | 改 | Quality Gate 介面 |
| `core/.claude/skills/{review,ship,plan-feature}/SKILL.md`、`core/.claude/agents/test-writer.md` | 改 | 引用 Quality Gate；plan-feature 範例移除 `pytest` |
| `core/.claude/agents/verifier.md` | 新增 | verifier |
| `tests/fixtures/claude_md_python_fastapi.golden.md` | 重新產生 | 模板刻意修改 |

## 風險與待確認

| 風險 | 影響 | 緩解 |
|---|---|---|
| 使用者專案的 CLAUDE.md 已產生、不會自動更新 | 既有專案仍引用「環境與指令」 | 預設不覆蓋既有檔案（現行行為）；README 說明升級時需手動合併 `## Quality Gate`（Phase 7 的 diff 功能再處理） |
| 「環境與指令」移除三行 → 使用者自訂 stack 若只填了舊欄位 | 產生的 Quality Gate 仍是佔位 | AC20 更新 `_template`；verifier 遇佔位回報 BLOCKED（AC27），不會誤判通過 |
| ruff 首次格式化改動大量檔案 | 與其他分支衝突 | 獨立 commit（P2-D3）；目前沒有其他進行中的分支 |
| verify.py 測試內再跑 pytest 造成遞迴或過慢 | CI 時間倍增 | `VERIFY_SKIP=test`；被跳過的 task 顯示 NOT RUN 而非 PASS |
| verifier 有 Bash，理論上可修改檔案 | 違反唯讀 | 文件禁止＋輸出要求 `git status` 前後比對；真正的限制依 permission / sandbox（Phase 1 文件已說明） |

## 實作計畫

分支：`feat/verify-command`（CP1–CP3）→ `feat/quality-gate`（CP4–CP5）→ `feat/verifier-agent`（CP6–CP7）→ CP8 於最後一個分支。

### CP1. 導入 ruff 並一次性格式化
- [x] 狀態（ruff 0.17.6；ruff check / format --check exit 0；pytest 171 passed + 5 xfailed；script 執行權限的 mode 變更落在 build commit da2e5ce）
- 修改內容：`pyproject.toml`（ruff dev、`[tool.ruff]`）、`uv.lock`；`uv run ruff check --fix .`、`uv run ruff format .` 的結果獨立 commit；`tests/test_packaging.py::test_dev_tools`
- 驗證：`uv run ruff check . && uv run ruff format --check . && uv run pytest -q`
- 預期結果：兩個 ruff 指令 exit 0；pytest 170+1 passed、5 xfailed（純格式化不改行為）
- 對應驗收條件：AC8、AC10
- 依賴：無

### CP2. `scripts/verify.py`
- [x] 狀態（實作前 7 failed → 實作後 7 passed；verify 4 PASS + NOT CONFIGURED，exit 0）
- 修改內容：先寫 `tests/test_verify_script.py`（AC1–AC7）→ 實作 `scripts/verify.py`
- 驗證：`uv run pytest tests/test_verify_script.py -v`；`uv run python scripts/verify.py verify; echo $?`
- 預期結果：實作前全部 failed（檔案不存在）；實作後全部 passed；verify 輸出 4 行 PASS + `type-check: NOT CONFIGURED`，exit 0
- 對應驗收條件：AC1–AC7
- 依賴：CP1

### CP3. CI 與 README 改用 verify
- [x] 狀態（verify exit 0）
- 修改內容：`ci.yml`、`tests/test_ci_config.py`、README「開發 Starter 本身」、`test_verify_script.py::test_readme_lists_tasks`
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：exit 0
- 對應驗收條件：AC9、AC11
- 依賴：CP2

### CP4. Core Quality Gate 介面
- [x] 狀態（實作前 8 failed → 實作後 15 passed；golden diff 僅新增 Quality Gate 段與工作方式兩行；CLAUDE.base 58 行；verify exit 0）
- 修改內容：先寫 `tests/test_quality_gate.py`（AC12、AC17–AC20）→ 改 `CLAUDE.base.md`、`_template/CLAUDE.stack.md`、review / ship / plan-feature skills、test-writer；重新產生 golden 並檢查 diff
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：實作前 AC12、AC17–AC20 對應測試 failed；實作後 exit 0；`CLAUDE.base.md` ≤ 100 行
- 對應驗收條件：AC12、AC17、AC18（verifier 部分於 CP6 補）、AC19、AC20
- 依賴：CP3

### CP5. python-fastapi Quality Gate
- [x] 狀態（實作前 5 failed → 實作後 20 passed；verify exit 0）
- 修改內容：`test_quality_gate.py`（AC13–AC16）→ 改 `stacks/python-fastapi/CLAUDE.stack.md`（移除「環境與指令」測試 / Lint / 型別行，新增 `## Quality Gate`）；重新產生 golden
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：實作前 AC13–AC15 failed；實作後 exit 0
- 對應驗收條件：AC13–AC16
- 依賴：CP4

### CP6. verifier agent
- [x] 狀態（實作前 6 failed → 實作後 6 passed；verify exit 0）
- 修改內容：`tests/test_agents.py`（AC21–AC24）→ 新增 `core/.claude/agents/verifier.md`；`test_cli.py` REAL_FILES 加入；`test_quality_gate.py` 補 verifier 引用檢查
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：實作前 AC21–AC24 failed；實作後 exit 0
- 對應驗收條件：AC18、AC21–AC25
- 依賴：CP5

### CP7. verifier 接入工作流程
- [x] 狀態（verify exit 0；AC26/27 記錄為 M10/M11）
- 修改內容：`/review` 第 4 步改交給 verifier；`CLAUDE.base.md`「工作方式」完成前檢查改為 verifier；手動驗證項目 M10、M11 寫入 `docs/testing/manual-verification.md`
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：exit 0
- 對應驗收條件：AC18；AC26、AC27 記錄為手動
- 依賴：CP6

### CP8. 整體驗收
- [x] 狀態（verify 4 PASS（3.15 與 3.9）；smoke exit 0，CLAUDE.md Quality Gate 七項皆有指令、verifier.md 存在）
- 驗證：`uv run python scripts/verify.py verify`；`claude-starter --target $(mktemp -d)` smoke 並檢查 CLAUDE.md 的 Quality Gate 段落與 `.claude/agents/verifier.md`
- 預期結果：verify exit 0（format-check、lint、validate-template、test 全 PASS）；smoke exit 0
- 對應驗收條件：全部
