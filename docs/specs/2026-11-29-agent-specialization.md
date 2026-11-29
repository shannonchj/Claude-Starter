# Agent Specialization（Phase 3 / P2）

- 狀態：完成（自動驗收全數通過；M12–M15 待手動）。原狀態：已確認（使用者預先授權：無需確認者直接執行，需確認者採建議預設並記錄）
- 日期：2026-11-29
- 來源：`docs/requirements/improvement-spec.md` §7、§8、§9
- 前置：Phase 2（verifier、Quality Gate）已完成

## 背景與目標

目前的 agent：code-reviewer（唯讀審查）、researcher（唯讀搜尋）、test-writer（寫測試）、verifier（唯讀驗證）。缺少：

- 跨模組 / schema / 新 SDK 時的**架構調查與方案比較**角色，`/plan-feature` 只叫 researcher 找檔案。
- 高風險變更的**獨立安全審查**；code-reviewer 只把安全當成六個重點之一。
- 一致的**委派格式**：各 agent 的輸入與輸出格式各自不同，沒有平行分工規則。

目標：新增 architect、security-reviewer 兩個唯讀 agent，並定義觸發條件，避免被過度使用；建立 subagent task contract 與 delegation rules，讓既有 agent 能逐步對齊。

## 非目標

- 不改寫既有 4 個 agent 的輸出格式（只提供對照表，逐步相容）
- 不新增會自動觸發 agent 的 hook
- 不在 GitHub review workflow 中加入 security-reviewer（成本與 secret 設定另議）

## 決策（預設採用並記錄）

| # | 問題 | 採用 | 理由 |
|---|---|---|---|
| P3-D1 | `/plan-feature` 是否呼叫 architect | 條件式：探索步驟判斷符合 architect 觸發條件才呼叫，否則照舊用 researcher | 改進規格 §7.4：小改動不需要 architect |
| P3-D2 | security-reviewer 的觸發方式 | `/review` 依 diff 判斷：變更檔案或內容符合觸發清單時，額外交給 security-reviewer；使用者也可直接要求 | 與 code-reviewer 分工，不是每次 review 都跑 |
| P3-D3 | architect 是否有 Bash | 沒有，只有 Read / Grep / Glob | 架構調查不需要執行命令；沒有 Bash 就一定不會修改檔案 |
| P3-D4 | security-reviewer 是否有 Bash | 有（用於 `git diff` / `git log`），禁止其他命令 | 需要取得 diff 範圍；實際限制依 permission / sandbox |
| P3-D5 | 文件位置 | `core/docs/agents/`（會複製到使用者專案），`docs/README.md` 新增 `agents/` 資料夾規則 | 委派規則是使用者專案的協作規範 |

## 驗收條件

### A. Architect

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC1 | `core/.claude/agents/architect.md` → frontmatter `name: architect`，`tools` 恰為 `{Read, Grep, Glob}` | 自動：`tests/test_agents.py::test_architect_tools` | [x] |
| AC2 | 同檔 → 輸出格式含 `## Current Architecture`、`## Proposed Options`、`## Recommendation`、`## Impact`、`## ADR Needed`、`## Open Questions` | 自動：`test_agents.py::test_architect_output_contract` | [x] |
| AC3 | 同檔 → 觸發條件列出：多模組 / 多層、DB schema / migration、新第三方服務或 SDK、API contract 重大改動、重構既有架構、多種方案有顯著 trade-off（6 項） | 自動：`test_agents.py::test_architect_triggers` | [x] |
| AC4 | 同檔 → 列出不需啟動的情境：小型 bug、typo、單檔簡單修改 | 自動：`test_agents.py::test_architect_non_triggers` | [x] |
| AC5 | 同檔 → 寫明「每個關於現況的敘述都要附 `檔案:行號`，查不到的寫進 Open Questions，不可假設」 | 自動：`test_agents.py::test_architect_evidence_rule` | [x] |
| AC6 | 同檔 → 寫明「不可修改檔案」與「不自行決定，推薦方案由主對話與使用者確認」 | 自動：`test_agents.py::test_architect_restrictions` | [x] |
| AC7 | 同檔 → 適用情境下至少 2 個方案（Option A / Option B），只有一個可行方案時要說明理由 | 自動：`test_agents.py::test_architect_requires_alternatives` | [x] |
| AC8 | `/plan-feature` 探索步驟 → 含「符合 architect 觸發條件時交給 architect」與「整合 architect 報告到規格的設計段」 | 自動：`test_agents.py::test_plan_feature_uses_architect_conditionally` | [x] |
| AC9 | 真實 session：`/plan-feature 修正 README 錯字` → 不啟動 architect | 手動：需真實 session（M12） | 待手動（M12） |
| AC10 | 真實 session：`/plan-feature 新增訂單資料表與付款 SDK 串接` → 啟動 architect，報告含至少 2 個 Option 與 `檔案:行號` 證據 | 手動：M13 | 待手動（M13） |

### B. Security Reviewer

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC11 | `core/.claude/agents/security-reviewer.md` → `name: security-reviewer`，`tools` 不含 `Edit`、`Write`、`MultiEdit`、`NotebookEdit` | 自動：`test_agents.py::test_security_reviewer_tools` | [x] |
| AC12 | 同檔 → `Status: PASS / FINDINGS / BLOCKED / NOT APPLICABLE` | 自動：`test_agents.py::test_security_reviewer_statuses` | [x] |
| AC13 | 同檔 → 每個 finding 欄位含 `ID`、`Severity`、`Category`、`File/Line`、`Evidence`、`Impact`、`Recommendation` | 自動：`test_agents.py::test_security_finding_fields` | [x] |
| AC14 | 同檔 → Severity 只允許 `Critical / High / Medium / Low` | 自動：`test_agents.py::test_security_severity_scale` | [x] |
| AC15 | 同檔 → 寫明「沒有證據的推測不可列為 finding，改列 Residual Risks」 | 自動：`test_agents.py::test_security_no_speculation` | [x] |
| AC16 | 同檔 → 寫明「不可修改檔案」與「不可自行接受風險」 | 自動：`test_agents.py::test_security_restrictions` | [x] |
| AC17 | 同檔 → 觸發清單含 10 項（authn/authz、session/token/credential、user input、SQL/ORM/file upload、external API/webhook、secrets/env、migration/資料刪除、permission/admin、deployment/infrastructure、reviewer 判定） | 自動：`test_agents.py::test_security_triggers` | [x] |
| AC18 | 同檔 → 寫明與 code-reviewer 的分工：只審安全類別，不重複回報一般正確性與風格問題 | 自動：`test_agents.py::test_security_scope_vs_code_reviewer` | [x] |
| AC19 | `/review` → 含「diff 符合 security-reviewer 觸發條件時另交給 security-reviewer」，且結果合併時重複項只保留一筆 | 自動：`test_agents.py::test_review_uses_security_reviewer_conditionally` | [x] |
| AC20 | 真實 session：只改 README 的 diff → `/review` 未啟動 security-reviewer | 手動：M14 | 待手動（M14） |
| AC21 | 真實 session：新增未驗證權限的 admin endpoint → `/review` 啟動 security-reviewer，回報 `Status: FINDINGS` 且 finding 含 `File/Line` 與 `Evidence` | 手動：M15 | 待手動（M15） |

### C. Task Contract 與 Delegation

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC22 | `core/docs/agents/agent-task-contract.md` → 定義 7 個欄位：Objective、Scope、Context / References、Constraints、Allowed Tools、Expected Output、Completion Criteria | 自動：`tests/test_agent_docs.py::test_task_contract_fields` | [x] |
| AC23 | 同檔 → 回報共通欄位含 Evidence、Files、Risks、Uncertainties | 自動：`test_agent_docs.py::test_report_common_fields` | [x] |
| AC24 | 同檔 → 有相容對照表，列出全部 6 個 agent（code-reviewer、researcher、test-writer、verifier、architect、security-reviewer）的現有輸出段落如何對應到共通欄位 | 自動：`test_agent_docs.py::test_compat_table_covers_all_agents`（比對 `core/.claude/agents/*.md` 檔名） | [x] |
| AC25 | `core/docs/agents/delegation-guidelines.md` → 含 8 條規則：可獨立且可整合才平行、不同時改同一檔案、唯讀研究 / 審查可平行、test-writer 與實作同檔時先分工或依序、主對話負責整合與決策、回報含證據、簡單任務不啟動多個 agent、平行成本可觀察 | 自動：`test_agent_docs.py::test_delegation_rules` | [x] |
| AC26 | 同檔 → 有「何時用哪個 agent」對照表，涵蓋 6 個 agent | 自動：`test_agent_docs.py::test_agent_selection_table` | [x] |
| AC27 | `core/docs/README.md` → 資料夾規則表有 `agents/`，文件導覽連結兩份文件且連結存在 | 自動：`test_agent_docs.py::test_indexed` ＋ 既有 `test_docs_index_links_resolve` | [x] |
| AC28 | `core/CLAUDE.base.md` → 「工作方式」含「委派 subagent 依 `docs/agents/`」一行，總行數 ≤ 100 | 自動：`test_agent_docs.py::test_claude_base_points_to_agent_docs` ＋ `test_template_structure.py::test_claude_base` | [x] |
| AC29 | 套用 python-fastapi → 產生專案含 `.claude/agents/architect.md`、`.claude/agents/security-reviewer.md`、`docs/agents/agent-task-contract.md` | 自動：`tests/integration/test_cli.py::test_apply_default_stack_real_templates` | [x] |
| AC30 | 所有 `core/.claude/agents/*.md` → frontmatter 有 `name`（等於檔名）、`description`、`tools` | 自動：`test_agents.py::test_all_agents_frontmatter` | [x] |

## 設計

### architect.md
- tools：Read, Grep, Glob
- 流程：讀 `docs/architecture/overview.md`、相關 ADR 與程式碼 → 描述現況（附 `檔案:行號`）→ 提出 ≥ 2 個方案 → 推薦與理由 → 影響（檔案 / 模組、資料流、API / contract、migration、測試）→ 是否需要 ADR → 待確認問題
- 輸出：改進規格 §7.5 格式

### security-reviewer.md
- tools：Read, Grep, Glob, Bash（僅 `git diff`、`git log`、`git show`）
- 檢查範圍：改進規格 §8.3 的 11 項
- 輸出：§8.5 格式，Severity 四級：Critical（可直接被利用、資料外洩或破壞）/ High / Medium / Low
- 與 code-reviewer 分工：code-reviewer 仍做基本安全檢查；security-reviewer 只在觸發時啟動、只審安全類別；`/review` 合併時同一問題只保留一筆，以 security-reviewer 的 severity 為準

### `/review` 與 `/plan-feature` 接入
- `/review` 第 2 步之後新增：變更檔案路徑或 diff 內容符合 security-reviewer 觸發清單 → 同時交給 security-reviewer（與 code-reviewer 平行，兩者唯讀）
- `/plan-feature` 第 2 步：符合 architect 觸發條件 → 交給 architect；否則照舊用 researcher；architect 的推薦方案寫進規格「設計」，「ADR Needed: yes」時依既有規則建立 ADR

### 檔案清單
| 檔案 | 動作 |
|---|---|
| `core/.claude/agents/architect.md`、`security-reviewer.md` | 新增 |
| `core/.claude/skills/plan-feature/SKILL.md`、`review/SKILL.md` | 改：條件式呼叫 |
| `core/docs/agents/agent-task-contract.md`、`delegation-guidelines.md` | 新增 |
| `core/docs/README.md`、`core/CLAUDE.base.md`、`README.md` | 改：索引與指標 |
| `tests/test_agents.py`、`tests/test_agent_docs.py`、`tests/integration/test_cli.py`、`scripts/verify.py` | 改 / 新增 |

## 風險與待確認

| 風險 | 影響 | 緩解 |
|---|---|---|
| architect / security-reviewer 被過度觸發 | token 成本上升 | 觸發條件明列、非觸發情境明列；delegation 規則「簡單任務不啟動多個 agent」；M12、M14 手動驗證 |
| 觸發判斷依賴模型理解，無法自動測試行為 | 觸發不穩定 | 靜態 contract 測試 ＋ 手動情境（M12–M15）；Phase 5 skill evals 收錄這些情境 |
| security-reviewer 與 code-reviewer 重複回報 | 結果冗長 | AC18、AC19 明定分工與合併規則 |
| security-reviewer 有 Bash | 理論上可執行其他命令 | 文件限定命令；實際限制依 permission / sandbox（Phase 1 安全文件） |

## 實作計畫

分支：`feat/architect-agent`（CP1–CP2）→ `feat/security-reviewer-agent`（CP3–CP4）→ `docs/agent-task-contract`（CP5–CP7）。

### CP1. architect agent
- [x] 狀態（實作前 8 failed → 實作後 15 passed；verify exit 0）
- 修改內容：`tests/test_agents.py` 補 AC1–AC7、AC30 → 新增 `architect.md`；`test_cli.py` REAL_FILES
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：實作前 AC1–AC7 對應測試 failed；實作後 exit 0
- 對應驗收條件：AC1–AC7、AC29（architect 部分）、AC30
- 依賴：無

### CP2. `/plan-feature` 條件式呼叫 architect
- [x] 狀態（實作前 1 failed → passed；verify exit 0；AC9/10 → M12/M13）
- 修改內容：`test_agents.py` 補 AC8 → 改 `plan-feature/SKILL.md`；手動項目 M12、M13
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：實作前 AC8 failed；實作後 exit 0
- 對應驗收條件：AC8；AC9、AC10 記錄為手動
- 依賴：CP1

### CP3. security-reviewer agent
- [x] 狀態（實作前 8 failed → 實作後 24 passed；verify exit 0）
- 修改內容：`test_agents.py` 補 AC11–AC18 → 新增 `security-reviewer.md`；REAL_FILES
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：實作前 failed；實作後 exit 0
- 對應驗收條件：AC11–AC18、AC29（security-reviewer 部分）
- 依賴：CP2

### CP4. `/review` 條件式呼叫 security-reviewer
- [x] 狀態（實作前 1 failed → passed；verify exit 0；AC20/21 → M14/M15）
- 修改內容：`test_agents.py` 補 AC19 → 改 `review/SKILL.md`；手動項目 M14、M15
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：實作前 AC19 failed；實作後 exit 0
- 對應驗收條件：AC19；AC20、AC21 記錄為手動
- 依賴：CP3

### CP5. Task contract 文件
- [x] 狀態（實作前 3 failed → 3 passed；verify exit 0）
- 修改內容：`tests/test_agent_docs.py`（AC22–AC24）→ 新增 `agent-task-contract.md`；`verify.py` TEMPLATE_TESTS 加入
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：實作前 failed；實作後 exit 0
- 對應驗收條件：AC22–AC24
- 依賴：CP4

### CP6. Delegation guidelines 與索引
- [x] 狀態（實作前 4 failed → 7 passed；CLAUDE.base 59 行；verify exit 0）
- 修改內容：`test_agent_docs.py`（AC25–AC28）→ 新增 `delegation-guidelines.md`、更新 `core/docs/README.md`、`CLAUDE.base.md`、README 目錄樹；重新產生 golden；REAL_FILES 加入 docs
- 驗證：`uv run python scripts/verify.py verify`；`wc -l core/CLAUDE.base.md`
- 預期結果：exit 0；≤ 100 行
- 對應驗收條件：AC25–AC29
- 依賴：CP5

### CP7. 整體驗收
- [x] 狀態（verify 4 PASS；smoke exit 0，6 個 agent 與 docs/agents/ 存在）
- 驗證：`uv run python scripts/verify.py verify`；`claude-starter --target $(mktemp -d)` smoke，確認 6 個 agent 與 `docs/agents/` 存在
- 預期結果：verify 4 PASS、exit 0；smoke exit 0
- 對應驗收條件：全部
