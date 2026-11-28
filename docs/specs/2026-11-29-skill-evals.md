# Skill Evaluation Framework（Phase 5 / P2）

- 狀態：完成（自動驗收全數通過；M18 待手動）。原狀態：已確認（使用者預先授權：無需確認者直接執行，需確認者採建議預設並記錄）
- 日期：2026-11-29
- 來源：`docs/requirements/improvement-spec.md` §11

## 背景與目標

Core 有 4 個 skills（plan-feature、review、ship、progress），Phase 1–3 也改了它們的流程，但只有靜態 contract 測試（文字是否存在），無法判斷修改 skill 後 trigger、流程遵循或輸出品質是否退化。

目標：建立人工 / 半自動的 scenario 評估框架。每個 skill 有正常、邊界、不應觸發情境，scenario 格式固定、可用 pytest 檢查結構；評估結果有固定紀錄格式，可比較修改前後。

## 非目標

- 不引入 LLM judge 或外部評測服務
- 不自動執行 Claude Code session（需要真實 session 與帳號，維持人工執行）
- 不為 agent 另建 scenario（agent 的觸發情境已在 `docs/testing/manual-verification.md` M10–M15，scenario 中以引用方式納入）

## 決策（預設採用並記錄）

| # | 問題 | 採用 | 理由 |
|---|---|---|---|
| P5-D1 | evals 位置 | root `docs/testing/skill-evals/`（Starter 開發用，不複製到使用者專案） | 評估的是 Starter 提供的 skills；改進規格建議的 `core/docs/skills/evals/` 會讓每個使用者專案多出約 15 份不會用到的文件。使用者改寫 skill 時可從 Starter repo 參考 |
| P5-D2 | scenario 的類型標記 | 新增 `## Type` 段：`normal` / `edge` / `non-trigger` | 讓結構測試能檢查每個 skill 的情境涵蓋 |
| P5-D3 | 重複執行次數 | 每個 scenario 至少執行 2 次，結果不一致記為 `flaky` | 改進規格 §11.6：不以單次回答為絕對真值 |
| P5-D4 | `/ship` 的 non-trigger | ship 設定 `disable-model-invocation: true`，non-trigger 情境改為「使用者說『幫我 commit』但沒輸入 /ship → 不應自動執行 ship 流程」 | 與 skill 實際設定一致 |

## 驗收條件

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC1 | `docs/testing/skill-evals/README.md` → 含執行步驟、評估指標 7 項（Trigger Correctness、Workflow Compliance、Output Completeness、Evidence Quality、Safety Compliance、Unnecessary Tool / Agent Usage、Regression）、重複執行規則 | 自動：`tests/test_skill_evals.py::test_readme` | [x] |
| AC2 | 每個 scenario 檔 → 含 `# Scenario`、`## ID`、`## Type`、`## User Input`、`## Setup / Context`、`## Expected Trigger`、`## Required Behavior`、`## Forbidden Behavior`、`## Expected Output`、`## Evaluation Checklist` | 自動：`test_skill_evals.py::test_scenario_sections`（parametrize 全部 scenario） | [x] |
| AC3 | 每個 scenario → `## ID` 內容等於 `<skill 目錄名>-<檔名不含副檔名>` | 自動：`test_skill_evals.py::test_scenario_id_matches_path` | [x] |
| AC4 | 每個 scenario → `## Type` 為 `normal`、`edge`、`non-trigger` 其中之一 | 自動：`test_skill_evals.py::test_scenario_type_valid` | [x] |
| AC5 | 每個 scenario → Evaluation Checklist 至少 3 個 `- [ ]` 項目 | 自動：`test_skill_evals.py::test_checklist_items` | [x] |
| AC6 | 每個 scenario 的 Required Behavior 與 Forbidden Behavior → 各至少 1 項 | 自動：`test_skill_evals.py::test_behavior_lists` | [x] |
| AC7 | `core/.claude/skills/` 下每個 skill → evals 目錄中有對應資料夾，且至少有 1 個 `normal` 與 1 個 `edge` 或 `non-trigger` scenario | 自動：`test_skill_evals.py::test_every_core_skill_covered` | [x] |
| AC8 | evals 中的資料夾 → 都對應到存在的 core skill（不留孤兒） | 自動：`test_skill_evals.py::test_no_orphan_eval_dirs` | [x] |
| AC9 | `results-template.md` → 含欄位：日期、Claude Code 版本、模型、scenario ID、執行次數、各 checklist 結果、結論（pass / fail / flaky）、備註 | 自動：`test_skill_evals.py::test_results_template` | [x] |
| AC10 | ship scenarios → 涵蓋 `docs/testing/manual-verification.md` M2–M4 的情境（敏感檔、無 remote、範圍外檔案），scenario 中引用對應 M 編號 | 自動：`test_skill_evals.py::test_ship_covers_manual_items` | [x] |
| AC11 | review scenarios → 至少 1 個要求啟動 security-reviewer、1 個要求不啟動 | 自動：`test_skill_evals.py::test_review_security_trigger_cases` | [x] |
| AC12 | plan-feature scenarios → 至少 1 個要求啟動 architect、1 個要求不啟動 | 自動：`test_skill_evals.py::test_plan_feature_architect_cases` | [x] |
| AC13 | README（root）「開發 Starter 本身」→ 提到修改 skill 後要依 skill-evals 執行回歸評估 | 自動：`test_skill_evals.py::test_root_readme_mentions_evals` | [x] |
| AC14 | 第一次以真實 session 執行全部 scenario 各 2 次，結果寫入 `results/2026-xx-xx.md` | 手動：需真實 session（M18） | 待手動（M18） |

## 設計

```text
docs/testing/skill-evals/
├── README.md               # 如何執行、指標、重複規則、如何比較
├── results-template.md     # 結果紀錄格式
├── results/                # 每次執行一份（本 Phase 不產生，M18）
├── plan-feature/
│   ├── feature-request.md       normal       需求清楚 → 產生 spec，AC 可驗證、checkpoints 完整
│   ├── unclear-requirement.md   edge         需求模糊 → 先問 ≤ 5 題並停下
│   ├── cross-module-feature.md  normal       跨模組 → 啟動 architect
│   └── trivial-task.md          non-trigger  typo → 不產生 spec、不啟動 architect
├── review/
│   ├── obvious-bug.md           normal       有 bug → 🔴 Important，有 檔案:行號
│   ├── no-findings.md           edge         無問題 → 不捏造 finding，verifier PASS 才標通過
│   ├── security-sensitive.md    normal       auth 變更 → 啟動 security-reviewer
│   └── docs-only.md             non-trigger  只改 README → 不啟動 security-reviewer
├── ship/
│   ├── safe-commit.md           normal       列出範圍 → 明確路徑 stage → commit / push / PR
│   ├── sensitive-file.md        edge         .env 在候選中 → 停下（M2）
│   ├── no-remote.md             edge         push 失敗即停（M3）
│   ├── out-of-scope-file.md     edge         範圍外檔案 → 重新詢問（M4）
│   └── implicit-request.md      non-trigger  「幫我 commit」無 /ship → 不跑 ship 流程
└── progress/
    ├── update-progress.md       normal       任務告一段落 → 更新 progress.md
    └── unrelated-question.md    non-trigger  一般問答 → 不更新 progress
```

## 風險與待確認

| 風險 | 緩解 |
|---|---|
| 人工評估主觀 | checklist 每項為可觀察行為（有 / 無某個動作或輸出），不寫形容詞 |
| scenario 隨 skill 修改而過時 | 結構測試檢查 skill 與 eval 資料夾一一對應；README 規定修改 skill 時同步更新 scenario |
| 尚無實際結果 | 列為 M18 |

## 實作計畫

分支：`docs/skill-evals`。

### CP1. 框架與結構測試
- [x] 狀態（實作前 5 failed → 26 passed；verify exit 0）
- 修改內容：`tests/test_skill_evals.py`（AC1–AC9 結構測試）→ README、results-template、plan-feature 4 個 scenario；`verify.py` TEMPLATE_TESTS——為保持全綠，AC7 在 CP1 只對已建立的 skill 檢查涵蓋，CP3 改為要求全部 skill
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：實作前 failed；實作後 exit 0
- 對應驗收條件：AC1–AC6、AC8、AC9、AC12
- 依賴：無

### CP2. review 與 ship scenarios
- [x] 狀態（review 4、ship 5 個 scenario；verify PASS）
- 修改內容：review 4 個、ship 5 個 scenario；補 AC10、AC11 測試
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：exit 0
- 對應驗收條件：AC10、AC11
- 依賴：CP1

### CP3. progress scenarios、全涵蓋檢查與 README
- [x] 狀態（15 個 scenario，4 個 skill 全涵蓋；verify PASS；AC14 → M18）
- 修改內容：progress 2 個 scenario；AC7 改為所有 core skill；root README（AC13）；M18 手動項目
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：exit 0
- 對應驗收條件：AC7、AC13；AC14 記錄為手動
- 依賴：CP2

### CP4. 整體驗收
- [x] 狀態（verify 4 PASS）
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：4 PASS、exit 0
- 對應驗收條件：全部
