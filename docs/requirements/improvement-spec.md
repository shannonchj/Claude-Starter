# Claude-Starter 改進規格（Template Hardening + Tier 2 Roadmap）

> 文件用途：提供 AI Coding Agent 依規格修改 Claude-Starter Repository。
> 本文件以目前提供的 `Claude-Starter-main.zip` 為基準。執行前，Agent 必須重新檢查 Repository 現況與 Git 狀態，若實際檔案已變更，先辨識差異，不可盲目套用。
> 原則：分階段實作、避免一次性重構；先提升既有功能可靠性與安全性，再導入 Tier 2 能力。

---

## 0. 執行規則與總體原則

### 0.1 Agent 開始前

1. 讀取 `CLAUDE.md`、`REVIEW.md`、`core/docs/README.md`、相關 Stack 文件及本規格。
2. 檢查 `git status`、目前 branch、最近 commit；不可覆蓋使用者未提交的修改。
3. Explore 既有程式、設定、腳本與工作流程，確認本規格中的路徑與描述仍正確。
4. 先建立 Implementation Plan，列出要修改/新增的檔案、每階段測試、風險及相依性。
5. 本規格要求的任何權限、Hook、Sandbox 或外部操作不得假設「Prompt 規則」就是安全控制。
6. 分階段執行。每個 Phase 完成後執行驗證並回報結果，避免一次完成所有項目後才測試。
7. 不要擅自引入新依賴；若需要，先說明目的、替代方案、維護成本與新增依賴。
8. 不要在測試中使用真實憑證、Production 資料、真實外部服務或會造成破壞的命令。
9. 本規格中「建議」的設計若與現有 Claude Code 支援能力、OS 或 Repository 實際狀況不符，先調查並提出相容方案；不可虛構設定欄位或 Hook 事件。

### 0.2 核心設計原則

- Core 與 Stack 分離；Core 不依賴特定技術棧。
- Stack 可覆寫或補充 Core，但行為須明確、可測試。
- 預設安全、最小權限、外部變更需明確授權。
- 自動化只執行確定性、低風險工作；不以 Hook 代替 AI 判斷。
- 所有重要結果可驗證；不接受 AI 宣稱測試通過但未實際執行。
- 保持模板對使用者既有檔案的非破壞性。
- 不為追求功能數量而增加 Agent、MCP 或 Hook；先確保其有清楚責任與使用情境。

---

# Phase 1 — Template Hardening（優先級最高）

## 1. 建立 Starter Generator 自身的測試

### 1.1 修改目的

Claude-Starter 本身是一個模板組合與產生工具，目前提供 CLI、檔案複製、設定合併、Markdown 組合、Review Scope 注入及 `.gitignore` 合併等邏輯。這些功能若沒有 Regression Tests，未來新增 Stack 或調整模板時可能破壞既有使用者專案。

### 1.2 目標

- 建立可重複執行的測試框架。
- 對 CLI 與主要純函式建立單元測試。
- 測試檔案生成、合併、略過、Force 覆蓋行為。
- 測試錯誤輸入與邊界條件。
- 不修改真實 Repository 檔案；測試使用 Temporary Directory 與 Fixture。
- 測試在 CI 中自動執行。

### 1.3 建議實作

先檢查 `pyproject.toml` 的測試工具設定。若目前沒有測試依賴，建議採用 `pytest`；若需新增，將其列入適當的 dev dependency 管理方式，並更新使用文件。

建議測試目錄：

```text
tests/
├── conftest.py
├── unit/
│   ├── test_copy_tree.py
│   ├── test_merge_settings.py
│   ├── test_split_sections.py
│   ├── test_merge_claude_md.py
│   ├── test_inject_review_scope.py
│   ├── test_merge_gitignore.py
│   └── test_write_if_allowed.py
└── integration/
    ├── test_cli_list.py
    ├── test_cli_apply_default_stack.py
    ├── test_cli_apply_custom_target.py
    ├── test_cli_invalid_stack.py
    └── test_cli_force_behavior.py
```

實際測試目錄可以依現有 Repository 慣例調整，但測試責任需涵蓋下列情境。

### 1.4 測試案例

#### `copy_tree`

- 來源檔案能正確複製並保留相對路徑。
- Destination 已存在且 `force=False` 時，跳過並回報 skipped。
- Destination 已存在且 `force=True` 時，覆蓋。
- `skip` 指定檔案不複製。
- `.gitkeep`、`__pycache__`、`.pyc` 不被複製。
- 來源空目錄不造成錯誤。
- 來源檔案與 Destination 路徑處理正確。

#### `merge_settings`

- 一般設定由 Stack 設定覆蓋 Core 設定（依目前函式定義）。
- `permissions` 清單合併且不重複。
- 非清單 permission value 的覆寫行為正確。
- `hooks` event 合併，不意外刪除 Core Hook。
- Stack 中 `_` 開頭的內部欄位不被輸出。
- Core/Stack 物件不因合併而被修改（如適用）。

#### `split_sections` / `merge_claude_md`

- 只辨識預期的二級標題格式。
- Stack 同名標題取代 Core 區段內容。
- Stack 新區段插入 Marker 位置。
- Marker 缺失時 extra sections 的 fallback 行為正確。
- Stack 沒有內容時保持 Core 文件。
- 多個相同標題或 Marker 的處理應有明確定義；若目前行為不安全或不確定，先提出方案再修改。
- 保留最後換行，避免產生多餘空白。

#### `inject_review_scope`

- Stack scope 正確注入指定 fenced block。
- 空 scope 或不存在檔案時保持原文件。
- 註解行與空白行被排除。
- 目標文件沒有 scope block 時不被破壞。
- 多個 scope block 的處理符合明確定義（目前應只取第一個，測試固定其行為或改善為明確錯誤）。

#### `merge_gitignore`

- 已存在規則不重複加入。
- Core 與 Stack 規則可合併。
- 關聯註解能正確保留。
- 空檔案、不存在檔案、來源不存在等情況正確。
- 多次執行具 Idempotency：第二次執行不會再次追加相同規則或造成空白膨脹。
- 特別測試註解與規則中間的空行行為。

#### CLI / `apply`

- `--list` 顯示可用 Stack。
- Default Stack 正確套用。
- 指定 Stack 正確套用。
- Invalid Stack 回傳非 0 exit code 並顯示可用選項。
- Target path 可建立並生成所需檔案。
- 預設不覆蓋已存在檔案。
- `--force` 覆蓋行為明確且測試完整。
- Core + Stack 的 Hooks、Skills、Agents、Settings、CLAUDE.md、REVIEW.md、`.gitignore` 結果符合預期。
- Windows 與 POSIX Python command 替換（若 CI 可測，採跨平台測試；否則用 mock）。
- 失敗時 exit code 與訊息清楚。

### 1.5 驗收條件

- [ ] 測試可在本機單一命令執行。
- [ ] 所有主要 Generator 合併函式有測試。
- [ ] CLI 至少有正常、錯誤、Force 三類整合測試。
- [ ] 測試使用隔離目錄，沒有修改 Repository 內真實模板檔。
- [ ] 測試結果在 CI 可見。
- [ ] Agent 提供測試結果、涵蓋範圍與尚未測試的風險。

---

## 2. Hook 測試與安全定位

### 2.1 修改目的

目前 Core 有 `block_dangerous_bash.py`、`protect_files.py`，Python FastAPI Stack 有 `ruff_format.py`。Hook 對安全與自動修改行為有直接影響，需建立測試並釐清它們是防護層，而非完整 Security Boundary。

### 2.2 目標

- 測試 Hook 的允許、拒絕、例外及錯誤情況。
- 明確定義各 Hook 的輸入、輸出、Exit Code 與 Claude Code Hook Protocol。
- Dangerous Bash Guard 不得宣稱能完整解析或阻擋所有危險 Shell 操作。
- Hook 出錯時，依 Hook 類型決定 Fail-Closed 或 Fail-Open，並記錄理由。
- 不因 Regex Guard 存在而放寬 Sandbox 或 Permission。

### 2.3 建議新增/調整

```text
core/.claude/hooks/
├── block_dangerous_bash.py
├── protect_files.py
└── README.md              # Hook contract、限制與測試方式

stacks/python-fastapi/hooks/
└── ruff_format.py

tests/
└── hooks/
    ├── test_block_dangerous_bash.py
    ├── test_protect_files.py
    └── test_ruff_format.py
```

如已有文件目錄或命名慣例，優先沿用。

### 2.4 Dangerous Bash Guard 測試方向

依實際規則測試目前攔截清單與允許清單。測試需包含：

- 已知危險命令及其常見變體。
- 安全命令不應被過度攔截。
- 多命令組合、空輸入、Malformed Input。
- Hook 輸入不是預期 JSON 格式時的行為。
- Regex 無法完整解析 Shell 的限制要寫進文件。
- 不執行真正危險命令；只測 Hook 判斷與回應。

不得在此階段以「增加更多 Regex」宣稱解決 Shell 安全問題。若規則需改善，採小步修改並補上對應測試。

### 2.5 Protect Files 測試方向

- 保護清單中檔案或路徑被修改時正確阻擋。
- 允許清單（例如必要的 example file）行為正確。
- 路徑正規化後仍可正確判斷。
- 相對路徑、絕對路徑、路徑 traversal、大小寫（依平台）測試。
- 不應誤阻擋合法專案檔。
- Hook 輸入缺少欄位或格式錯誤時，依安全政策處理。

### 2.6 Formatter Hook 修改規格

目前 Python Formatter Hook 執行 Ruff，且可能將 format 與 lint autofix 合併。建議將自動修改範圍縮小、結果明確回報。

目標行為：

- `ruff format`：可作為 PostToolUse 自動格式化。
- `ruff check --fix`：不應預設在每次編輯後自動執行；改由明確 Quality Check 或使用者確認的修正流程執行。
- Ruff 未安裝、執行失敗、Timeout、非零 Exit Code 必須有可觀察的訊息；不可靜默假裝成功。
- Formatter 不應修改非 Python 檔案。
- Hook 需避免無限重複觸發或同一檔案反覆修改。
- Hook 本身應有 Timeout 與合理的錯誤處理。

若 Claude Code Hook 的回傳格式不適合直接顯示診斷，請依官方支援協定設計回報方式；不可自行創造無效欄位。

### 2.7 驗收條件

- [ ] 所有 Hooks 有測試。
- [ ] Dangerous Bash Guard 文件明確聲明 heuristic guard，不是 Sandbox。
- [ ] Formatter 僅自動執行格式化；Lint Autofix 有明確控制。
- [ ] Hook Error/Timeout/Tool Missing 有可觀察的診斷。
- [ ] 測試不執行破壞性命令。

---

## 3. `/ship` Skill：Git Staging、Commit、Push、PR 授權

### 3.1 修改目的

`/ship` 涉及本機檔案與外部 GitHub 操作。需避免誤提交敏感檔案、無關修改，或在使用者未明確授權下 Push/建立 PR。

### 3.2 目標

- Staging 不預設使用 `git add .` 或 `git add -A`。
- Commit 前列出預計提交檔案與 Diff。
- 檢查 Sensitive Files、`.env`、憑證、金鑰、Debug Data。
- Push、PR Creation、Deployment 等外部操作有清楚授權定義。
- `/ship` 的授權範圍與 Core 外部操作規則不矛盾。
- 不強制改變使用者既有 Git Branch Strategy。

### 3.3 建議工作流程

```text
/ship
  ↓
檢查 Git Status / Branch
  ↓
列出候選變更檔案
  ↓
檢查 Diff、敏感檔案與非預期變更
  ↓
列出 Stage 清單
  ↓
使用明確路徑 Stage（避免 blanket add）
  ↓
再次檢查 Staged Diff
  ↓
執行 Quality Gate
  ↓
Commit Message 建議/確認
  ↓
Commit
  ↓
Push / PR（依授權政策確認）
```

### 3.4 授權模式需明確定義

請在 Skill 與 Core Policy 中選擇一致模式：

**模式 A：每個外部動作逐一確認**
- Commit、Push、PR 分別確認。
- 安全性高、互動較多。

**模式 B：`/ship` 作為一次性明確授權**
- 使用者輸入 `/ship` 即授權本次流程中事先列明的 Commit、Push、PR 行為。
- Agent 必須在執行前列出目標 Branch、Remote、Commit、PR Target 與將影響的資源。
- 若實際行為超出列明範圍，重新詢問。
- Deployment、Production、資料庫變更等仍不包含在 `/ship` 授權內，除非另外明確授權。

依目前模板的安全原則，建議採模式 A 或「模式 B + 事前明確列出範圍」，由專案 Owner 決定並寫成唯一規則。

### 3.5 驗收條件

- [ ] `/ship` 不使用未檢查的 blanket staging。
- [ ] Commit 前顯示 Staged Diff 與檔案清單。
- [ ] Sensitive File Check 有明確步驟。
- [ ] Push/PR 授權規則在 Core 與 Skill 一致。
- [ ] 未授權時不得執行外部操作。
- [ ] 有測試情境或可檢查的 Skill Acceptance Cases。

---

## 4. Permission Policy 與 Sandbox

### 4.1 修改目的

現有 Permission、Hook、Agent Prompt 是不同控制層。Prompt 不能當成權限隔離；Regex Hook 也不是完整 OS Security Boundary。需明確說明各層職責並評估 Claude Code Sandbox 的實際支援與可用性。

### 4.2 目標

- 文件定義 Prompt / Tool Allowlist / Permission / Hook / Sandbox 的不同責任。
- 預設禁止 Agent 接觸 Production Credentials 與 Production DB。
- 專案 Repository 以外的寫入需要額外授權或隔離。
- Network Access 採最小需求。
- External Mutations（Push、PR、Deployment、API Write、DB Write）需明確確認。
- 對 Sandbox 設定做平台相容性檢查，不虛構設定。

### 4.3 建議新增文件

```text
core/docs/security/
├── security-model.md
├── permission-policy.md
└── sandbox-policy.md
```

內容至少定義：

#### Security Control Layers

| 層 | 職責 | 不應依賴它單獨完成 |
|---|---|---|
| Instructions / Rules | 行為指引、操作流程 | 強制安全限制 |
| Tool Allowlist | 限定可用工具 | OS-level 檔案/網路隔離 |
| Permission | 工具/操作授權與確認 | 完整防止間接命令 |
| Hook | 確定性檢查、阻擋、提示 | 完整解析所有 Shell |
| Sandbox | OS/執行環境隔離 | 業務正確性與測試 |
| CI | 對產出執行品質檢查 | 防止 Agent 所有外部操作 |

#### Default Policy

- Agent 在 Repository 內完成工作。
- 不讀取或使用 Production Secrets。
- 不連接 Production Database。
- Network 依任務需求開啟，預設最小化。
- 安裝套件或執行外部下載腳本需審核。
- Production/Deployment/External Mutation 不屬於一般開發授權。
- Local Test DB 使用專用帳號與可重建資料。

### 4.4 Sandbox 實作方式

先確認當前 Claude Code 版本、OS 與官方 Sandbox 支援範圍，再選擇實作：

- 若可用原生 Sandbox：提供可選/推薦設定與文件。
- 若特定 OS 不支援：說明限制並提供替代方式（例如容器化開發環境），不得宣稱同等隔離。
- 不要在 Starter 預設強制使用會破壞使用者工作流程的 Sandbox。
- Sandbox Profile 如需 CLI 支援，應設為明確可選設定，並具備驗證與文件。

### 4.5 驗收條件

- [ ] Security Policy 文件完整。
- [ ] Permission 與 Sandbox 的設定經官方文件確認。
- [ ] Production 資源預設不可接觸。
- [ ] Network/外部操作政策明確。
- [ ] 有不同 OS/Claude Code 版本的相容性說明。
- [ ] 不把 Hook/Prompt 宣稱為唯一安全防線。

---

# Phase 2 — Verification System

## 5. CI Quality Gate

### 5.1 修改目的

將 AI 開發規範中的「必須測試」轉化為可自動執行、可重複且可供 PR 驗證的 Quality Gate。

### 5.2 目標

- CI 自動執行 Starter Tests。
- 檢查 Python Code Formatting、Lint、Type Checking（依現有設定與適用範圍）。
- 不讓未執行或失敗的檢查被誤報為通過。
- 將指令集中定義，避免 Skills、文件與 CI 各自使用不同命令。
- Stack 的 Quality Gate 可覆寫或擴充 Core，但需有明確介面。

### 5.3 建議實作

先檢查現有 `pyproject.toml`、GitHub Actions 與專案的 Python 支援版本，再決定工具及 Workflow。

建議 CI 檢查：

1. Install project/dev dependencies。
2. Run Starter Unit Tests。
3. Run CLI Integration Tests。
4. Validate JSON Settings。
5. Validate Template Structure。
6. Run lint/format checks on Starter Python code。
7. 若有適用的 type check，執行並回報。

建議 Workflow：

```text
.github/workflows/
└── ci.yml
```

如目前 Repository 已有 Workflow，整合而非重複建立。

### 5.4 Quality Gate Command Contract

定義一個文件化的標準檢查命令，例如 `verify`（可使用 Makefile、Task Runner、Python CLI 或文件指令；選擇與現有專案相容的最簡方案）。

至少包含：

- `test`
- `lint`
- `format-check`
- `validate-template`
- `verify`（整合上述適用項目）

Python FastAPI Stack 的指令另定義在 Stack 文件，不應硬寫進 Core。

### 5.5 驗收條件

- [ ] CI 可在 Pull Request 與適當 branch push 執行。
- [ ] CI 有明確 Fail/Pass 狀態。
- [ ] Starter Tests 與 Template Validation 都被執行。
- [ ] 指令在文件中一致。
- [ ] 不會因缺少工具而默默略過必須檢查的項目。
- [ ] 失敗時能清楚定位錯誤。

---

## 6. 新增 Verifier Agent

### 6.1 修改目的

將「測試執行與品質驗證」從 Implementation Agent 的自我檢查拆分，降低漏測或自我判斷偏誤。

### 6.2 目標

Verifier 專責：

- 執行專案定義的 Quality Gate。
- 檢查測試是否真的執行。
- 檢查 Test、Lint、Type Check、Build 的結果。
- 確認驗收條件與實際測試之間的對應。
- 回報失敗、未測、風險與證據。
- 不修改產品程式碼；必要修正由 Main/Implementation Agent 執行。

### 6.3 建議檔案

```text
core/.claude/agents/verifier.md
```

### 6.4 Agent Output Contract

```md
## Verification Summary

Status: PASS / FAIL / BLOCKED / NOT RUN

## Commands Executed
- command:
- exit code:
- result:

## Acceptance Criteria
- criterion:
- evidence:
- status:

## Failures
- issue:
- evidence:
- affected files:

## Not Verified
- item:
- reason:

## Risks
- risk:
- severity:
```

### 6.5 權限

- Read、Grep、Glob。
- Bash 僅允許必要的測試、Lint、Type Check、Build、Git Diff 命令；實際權限由 Permission/Sandbox 控制。
- 不提供產品檔案寫入工具。
- 不提供外部系統 Mutating Tool。

### 6.6 驗收條件

- [ ] Verifier Agent 文件完整。
- [ ] 能依 Stack 的 Quality Gate 執行檢查。
- [ ] 不修改產品程式碼。
- [ ] 回報 PASS/FAIL/BLOCKED/NOT RUN。
- [ ] 不能將未執行項目標示 PASS。
- [ ] Main Agent 能依報告修正並重新驗證。

---

# Phase 3 — Agent Specialization（Tier 2）

## 7. 新增 Architect Agent

### 7.1 修改目的

當功能跨多個模組、涉及資料流、資料庫或外部服務時，將架構探索與方案評估獨立出來，避免 Main Agent 未充分調查便開始實作。

### 7.2 目標

Architect：

- 研究既有 Architecture 與 Coding Conventions。
- 定義模組責任、資料流、介面及依賴。
- 提出可行方案與 Trade-offs。
- 指出風險、相容性、Migration 與測試需求。
- 建議 ADR（若有重要架構決策）。
- 不直接實作或修改檔案。
- 不自行批准重大決策；由 Main Agent 與使用者依專案政策確認。

### 7.3 建議檔案

```text
core/.claude/agents/architect.md
```

### 7.4 建議 Trigger

- Feature 涉及多個模組或 Layer。
- Database Schema / Migration。
- 新增第三方服務或 SDK。
- API Contract 重大改動。
- 重構既有架構。
- 多種技術方案存在顯著 Trade-offs。

小型 Bug、Typo、單檔簡單修改不需要啟動 Architect。

### 7.5 Output Contract

```md
## Architecture Investigation

## Current Architecture
- relevant components:
- current patterns:

## Proposed Options
### Option A
- design:
- benefits:
- trade-offs:
- risks:

### Option B
...

## Recommendation
- recommended option:
- rationale:

## Impact
- files/modules:
- data flow:
- API/contract:
- migration:
- tests:

## ADR Needed
- yes/no
- reason:

## Open Questions
```

### 7.6 驗收條件

- [ ] Architect 只讀、不修改檔案。
- [ ] 方案必須基於 Repository 現況，不得憑空假設。
- [ ] 至少在適用情境下提供替代方案與 Trade-offs。
- [ ] Main Agent 能整合 Architect 報告形成 Plan。
- [ ] Trigger 規則避免過度使用。

---

## 8. 新增 Security Reviewer Agent（條件式使用）

### 8.1 修改目的

對高風險功能提供獨立 Security Review，避免一般 Code Review 未涵蓋安全問題。

### 8.2 Trigger

- Authentication / Authorization。
- Session、Token、Credential。
- User Input / Validation。
- SQL、ORM Query、File Upload。
- External API、Webhook。
- Secrets、Environment Variables。
- Database Migration / Data Destruction。
- Permission、Admin Function。
- Deployment、Infrastructure。
- 任何 Reviewer 判定涉及安全風險的變更。

### 8.3 目標

檢查：

- Authentication 與 Authorization 邊界。
- Input Validation。
- Injection / Unsafe Query。
- Secret Exposure。
- Sensitive Data Logging。
- File / Path Handling。
- Dependency / Supply Chain Risk（依 Scope）。
- CORS、CSRF、Rate Limit 等（依應用適用性）。
- Error Handling 是否洩漏資訊。
- Migration / Data Integrity。
- 測試是否涵蓋安全失敗案例。

### 8.4 建議檔案

```text
core/.claude/agents/security-reviewer.md
```

### 8.5 Output Contract

```md
## Security Review Summary

Status: PASS / FINDINGS / BLOCKED / NOT APPLICABLE

## Findings
- ID:
- Severity:
- Category:
- File/Line:
- Evidence:
- Impact:
- Recommendation:

## Areas Reviewed

## Areas Not Reviewed

## Residual Risks
```

Security Reviewer 只能提出 Finding，不可直接修改程式碼或自行接受風險。

### 8.6 驗收條件

- [ ] Agent 僅在高風險情境啟動。
- [ ] Findings 有 Severity、Evidence、Impact、Recommendation。
- [ ] 不將沒有證據的猜測列為確定漏洞。
- [ ] 不修改檔案。
- [ ] Review Scope 與一般 Reviewer 不重複到造成不必要成本。

---

## 9. Subagent Task Contract 與 Delegation Rules

### 9.1 修改目的

建立一致的 Agent 任務格式與平行分工規則，避免 Subagents 重複探索、任務重疊或回報難以整合。

### 9.2 目標

每個 Subagent Task 至少包含：

- Objective。
- Scope。
- Context / References。
- Constraints。
- Allowed Tools。
- Expected Output。
- Completion Criteria。

### 9.3 建議新增文件

```text
core/docs/agents/
├── agent-task-contract.md
└── delegation-guidelines.md
```

### 9.4 Delegation Rules

- 只有可獨立完成、且結果可整合的任務才平行化。
- 避免多個 Agent 同時修改相同檔案。
- Read-only Research / Review 可平行。
- Test Writer 與 Implementation 若涉及同一檔案，先明確分工或依序執行。
- Main Agent 負責整合與最終決策。
- Agent 回報需包含 Evidence、Files、Risks、Uncertainties。
- 不因任務簡單而啟動多個 Agent。
- 對平行 Agent 的成本與效益保持可觀察。

### 9.5 驗收條件

- [ ] Task Contract 文件完成。
- [ ] Delegation Rules 明確。
- [ ] 現有 Researcher、Test Writer、Code Reviewer 的輸出格式可依規範逐步統一。
- [ ] 不要求一次重寫所有既有 Agents；可逐步相容化。

---

# Phase 4 — MCP Integrations（Tier 2）

## 10. MCP 整合架構與安全規範

### 10.1 修改目的

目前 `core/.mcp.json` 為空設定，應維持 Core 不預設綁定任何外部服務。MCP 以可選 Integration 方式加入，避免模板對特定帳號、Token 或服務產生依賴。

### 10.2 目標

- MCP 以 Optional Integration 管理。
- Core 不要求 MCP Server 或 Token。
- Integration 文件包含用途、安裝、設定、權限、風險、移除方式。
- Read-only 與 Write-capable Integrations 明確區分。
- Secrets 不寫入版本控制。
- MCP Server 與工具來源需經審查。
- 每個 Integration 有最小權限設定與驗證方法。

### 10.3 建議文件結構

```text
core/docs/integrations/mcp/
├── overview.md
├── security.md
└── setup.md

integrations/
├── documentation/
│   ├── README.md
│   └── example-config.json
├── github-readonly/
│   ├── README.md
│   └── example-config.json
└── postgres-readonly/
    ├── README.md
    └── example-config.json
```

此結構可依 Starter Generator 的現有架構調整。不要在本階段實作所有 Integration。

### 10.4 第一個 MCP：官方 Documentation

優先考慮 Documentation MCP，目的：

- 查詢官方 API / SDK 文件。
- 查詢特定版本。
- 避免 AI 使用過時記憶。
- 研究結果需記錄官方來源、版本與適用範圍。

使用流程：

```text
Task
  ↓
Identify API / SDK / Version
  ↓
Documentation MCP Search
  ↓
Read Official Docs
  ↓
Confirm Version / Compatibility
  ↓
Implementation Plan
```

### 10.5 第二個 MCP：GitHub Read-only

若有導入，先以 Read-only 為主：

- Repository。
- Issues。
- Pull Requests。
- CI Status。
- Discussions（如適用）。

Write Actions（建立 Issue、Comment、PR、修改 Repo）另行授權與設定，不應與 Read-only 權限混為一談。

### 10.6 Database MCP

若導入 Database MCP：

- 優先 Read-only。
- 使用專用帳號。
- 僅限 Local/Development Database。
- 不提供 Production Credential。
- Write、Migration、Delete 需另外設計確認流程。
- 不將真實敏感資料放入 Agent Context。
- 文件需說明資料外洩與查詢風險。

### 10.7 驗收條件

- [ ] Core 無必需 MCP 依賴。
- [ ] MCP Setup/Security 文件完整。
- [ ] Integration 可選、可移除。
- [ ] 範例設定不包含 Secret。
- [ ] Read-only / Write 權限清楚分開。
- [ ] 至少完成 Documentation MCP 的概念與設定驗證；是否實作可依當前官方服務及需求決定。
- [ ] 不因 MCP 導入而放寬既有 Permission。

---

# Phase 5 — Skill Evaluation（Tier 2）

## 11. 建立 Skills Evaluation Framework

### 11.1 修改目的

目前 Skills 有流程與輸出規範，但尚無系統性測試，無法在修改 Skill 後判斷 Trigger、Workflow Compliance 或輸出品質是否退化。

### 11.2 目標

- 為核心 Skills 建立 Scenario Cases。
- 驗證 Trigger / Non-trigger。
- 驗證 Workflow Compliance。
- 驗證 Required Output。
- 驗證安全與 Permission Policy。
- 修改 Skill 後可執行 Regression Evaluation。
- 第一版採人工檢查或半自動評估，不要求立即建置複雜評測平台。

### 11.3 建議目錄

```text
core/
└── docs/skills/evals/
    ├── README.md
    ├── plan-feature/
    │   ├── feature-request.md
    │   ├── unclear-requirement.md
    │   └── trivial-task.md
    ├── review/
    │   ├── obvious-bug.md
    │   └── no-findings.md
    ├── ship/
    │   ├── safe-commit.md
    │   └── sensitive-file.md
    └── progress/
        └── update-progress.md
```

可視需要另建 evaluator script，但不要一開始就引入外部 LLM Judge 依賴。

### 11.4 每個 Scenario 格式

```md
# Scenario

## ID
skill-name-case-name

## User Input
...

## Setup / Context
...

## Expected Trigger
...

## Required Behavior
- ...

## Forbidden Behavior
- ...

## Expected Output
- ...

## Evaluation Checklist
- [ ] ...
```

### 11.5 評估指標

- Trigger Correctness。
- Workflow Compliance。
- Output Completeness。
- Evidence Quality。
- Safety Compliance。
- Unnecessary Tool / Agent Usage。
- Regression。

### 11.6 驗收條件

- [ ] 至少為現有核心 Skills 建立代表性 Scenario。
- [ ] 每個 Skill 至少包含正常情境、邊界/模糊情境、應避免觸發情境（依 Skill 適用性）。
- [ ] Evaluation 有可人工執行的 Checklist。
- [ ] Skill 修改後可用相同 Scenario 比較。
- [ ] 評測結果不以單次 LLM 回答作為絕對真值。

---

# Phase 6 — Workflow Automation（Tier 2）

## 12. SessionStart / Notification Hooks（可選）

### 12.1 修改目的

改善長時間或多 Session 工作的資訊銜接與使用者通知，但避免每次 Session 自動載入大量 Context。

### 12.2 SessionStart 目標

- 顯示或提示目前 Branch、Git Status。
- 提示是否有 `docs/progress.md`。
- 可提示使用者載入 Progress/Task Context。
- 不自動讀取整個 Progress Archive。
- 不在 Hook 中執行昂貴或會改變專案狀態的操作。
- 不在 SessionStart 自動修改檔案。

### 12.3 Notification 目標

- 在 Claude Code 支援的 Notification Event 下，提供等待使用者回應/權限確認的通知。
- 使用 OS 支援方式；平台不支援時需 gracefully degrade。
- 不傳送敏感內容至第三方通知服務。
- 可關閉；不應影響 Agent 工作本身。

### 12.4 驗收條件

- [ ] Hook 可選、可停用。
- [ ] 不大量增加 Context。
- [ ] 不改動檔案或外部狀態。
- [ ] 跨平台限制有文件。
- [ ] Notification 不包含 Secrets 或敏感任務內容。

---

# Phase 7 — Template Upgrade / Validation（中期建議）

## 13. Generator 的安全更新與驗證功能

### 13.1 修改目的

目前 Generator 提供預設不覆蓋已存在檔案與 `--force`，但未來使用者客製化模板檔案後，Force Update 可能覆蓋個人修改。需改善更新前可見性與驗證能力。

### 13.2 目標

新增 CLI 功能前，先評估目前 CLI 結構與維護成本。優先實作不會修改檔案的 Validation / Dry Run，再考慮 Diff / Backup / Manifest。

建議命令：

```bash
claude-starter --validate
claude-starter --dry-run
```

可選後續：

```bash
claude-starter --diff
claude-starter --backup
```

### 13.3 `--validate`

檢查：

- Stack 是否有效。
- Template 必要檔案是否存在。
- JSON 設定是否可解析。
- Hooks / Skills / Agents 的目錄結構是否符合預期。
- CLAUDE Markdown Marker 是否存在或符合組合規則。
- Review Scope 格式是否可處理。
- Template 的引用檔案是否缺漏。
- 不修改 Target。

### 13.4 `--dry-run`

- 顯示將新增、略過、覆蓋的檔案。
- 顯示設定合併摘要。
- 顯示 Stack 選擇。
- 不寫入檔案。
- Exit Code 可反映錯誤。

### 13.5 `--diff`（後續）

- 顯示 Template 與 Target 的差異。
- 不直接覆蓋。
- 大檔案或敏感內容應避免在輸出中洩漏 Secret。
- 若無法判斷模板版本或來源，明確提示。

### 13.6 Manifest / Version（後續）

若建立 Manifest，記錄：

- Template Name。
- Template Version。
- Stack。
- Generated Files。
- Generator Version。
- 產生時間（如有必要）。
- 不記錄 Secrets 或敏感資料。

### 13.7 驗收條件

- [ ] `--validate` 不修改 Target。
- [ ] `--dry-run` 不修改 Target。
- [ ] Dry Run 顯示操作明細。
- [ ] Validation 能檢查必要模板結構與設定。
- [ ] Diff/Backup/Manifest 不列為本階段必做，需另行評估。

---

# 14. Python FastAPI Stack 的品質設定補強

## 14.1 修改目的

Core 需保持技術棧中立，Python FastAPI 的品質工具與指令應由 Stack 定義。

### 14.2 目標

- Stack 文件統一測試、Lint、Format、Type Check 指令。
- Core Skill 不硬寫 Python 專屬指令。
- `/review`、`/ship`、Verifier 可讀取 Stack Quality Gate。
- Ruff Format 與 Ruff Lint Autofix 分離。
- Mypy、Pytest 等工具是否必需，需檢查目前專案依賴與設定後再決定。

### 14.3 建議 Stack 文件

在 `stacks/python-fastapi/CLAUDE.stack.md` 或專屬文件新增：

```md
## Quality Gate

### Format Check
...

### Lint
...

### Type Check
...

### Unit Tests
...

### Integration Tests
...

### Full Verification
...
```

若要讓 Generator 可程式化讀取，後續可考慮獨立 `quality-gate` 設定檔，但不要在此階段為單一 Stack 過度設計。

### 14.4 驗收條件

- [ ] Python FastAPI Stack 的 Quality Gate 明確。
- [ ] 指令與實際工具設定一致。
- [ ] Core 文件沒有 Python 專屬命令硬編碼。
- [ ] Ruff Formatter 不自動執行 Lint Autofix。
- [ ] 缺少必要工具時有清楚提示。

---

# 15. 建議分階段交付與優先順序

## P0 — 必須先完成（Template Hardening）

1. Generator Tests。
2. Hooks Tests。
3. `/ship` staging 與 external-action authorization 修正。
4. Permission/Sandbox Policy 文件與設定評估。
5. Template Validation 的基本測試（可納入 Generator Tests）。

## P1 — 接著完成（Verification）

1. CI Workflow。
2. Quality Gate Command/Documentation。
3. Verifier Agent。
4. Python FastAPI Stack Quality Gate 明確化。
5. Formatter Hook 錯誤回報與 Autofix 範圍調整。

## P2 — Tier 2 Agent 能力

1. Architect Agent。
2. Security Reviewer。
3. Subagent Task Contract。
4. Delegation Rules。

## P2 — Tier 2 External Tooling

1. MCP Security / Integration Architecture。
2. Documentation MCP 優先。
3. GitHub Read-only MCP（依需求）。
4. Database Read-only MCP（慎重且可選）。

## P2 — Tier 2 Reliability

1. Skill Evaluation Scenarios。
2. Skill Regression Checklist。
3. SessionStart Hook（可選）。
4. Notification Hook（可選）。

## P3 — 中期 Generator 功能

1. `--validate`。
2. `--dry-run`。
3. `--diff`。
4. Backup。
5. Manifest / Template Version / Upgrade Strategy。

---

# 16. Definition of Done（本次修改總驗收）

本次修改完成時，Agent 必須確認：

## Repository Safety

- [ ] 沒有覆蓋使用者原有未提交修改。
- [ ] 沒有將 Secrets、Tokens、Local Config、測試資料提交。
- [ ] 新增設定均符合目前 Claude Code 支援的格式。
- [ ] Core/Stack 分層未被破壞。

## Tests

- [ ] Generator Unit Tests Pass。
- [ ] CLI Integration Tests Pass。
- [ ] Hook Tests Pass。
- [ ] CI Workflow 成功執行（若本次包含 CI）。
- [ ] 未執行的測試明確列出，不得宣稱全數通過。

## Security

- [ ] `/ship` 授權規則一致。
- [ ] Staging 使用明確檔案清單。
- [ ] Hook 的 Security Limitations 已記錄。
- [ ] Sandbox/Permission Policy 已文件化並驗證設定。
- [ ] 無 Production Access。

## Documentation

- [ ] 新增與修改文件已更新索引。
- [ ] Skill/Agent 文件的 Trigger、Scope、Restrictions、Output 清楚。
- [ ] Core 不硬編碼 Stack 專屬指令。
- [ ] MCP/Automation 為 Optional，不造成 Core 必要依賴。

## Final Report

Agent 最終需提供：

1. Summary。
2. 修改檔案清單。
3. 每個 Phase 的實作結果。
4. 測試命令及實際結果（含 Exit Code）。
5. 未完成項目與原因。
6. Security / Compatibility Considerations。
7. 是否需要使用者決策。
8. 建議後續 Issue / Phase。

---

# 17. 給 AI Coding Agent 的執行指令

請依照本規格執行，但不要一次實作所有 Phase。

第一輪請先完成 Explore 與 Plan：

1. 確認 Repository 現況與本規格是否一致。
2. 檢查目前 Branch、Git Status、未提交變更。
3. 將本規格分解成獨立、可驗收的 Issues/Tasks。
4. 提出修改順序與依賴。
5. 明確列出每個 Task 修改哪些檔案及測試方式。
6. 先提出 Phase 1（P0 Template Hardening）的實作計畫，等待使用者確認後才修改。

完成 Phase 1 後：

- 執行全部相關 Tests。
- Review Diff。
- 驗證沒有破壞 Generator 的既有行為。
- 回報結果並等待確認，再進入 Phase 2。

禁止：

- 一次性重構整個 Repository。
- 未經確認新增大型依賴。
- 直接修改使用者既有客製化設定。
- 只新增文件而不驗證設定是否實際有效。
- 將 Prompt 或 Regex Hook 宣稱為完整安全隔離。
- 將未執行的 Test、Lint、CI 說成 Pass。
- 未授權 Push、PR、Deployment 或 Production 操作。
