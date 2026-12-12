# PR review 必要檢查不可被繞過

- 狀態：完成（自動驗收全數通過；AC7–AC11 待手動驗證 M30–M34）
- 日期：2026-12-13
- 分支：`fix/review-gate-bypass`
- 來源：`claude-starter-revision-plan.md` Phase B

## 背景與目標

1. `plan` job 的 `if` 在 label 不是 `claude-review`、PR 來自 fork、PR 是 draft 時會被 skip，`summary` 跟著被 skip。GitHub 文件：「A job that is skipped will report its status as "Success". It will not prevent a pull request from merging, even if it is a required check.」（Actions「Control jobs with conditions」，2026-12-13 查證）
   - `summary` 失敗後加任意 label → 新 run 的 `summary` 被 skip → required check 通過
   - fork PR 的 `summary` 一律 skipped，等於通過
2. `plan`、`summary` 執行 PR head 版本的腳本，規則卻讀 base 分支；PR 不小心改壞腳本時，自己的閘門會誤判通過
3. （實作時發現）`summary.if` 要求 `needs.plan.result == 'success'`：`plan` 失敗時 `summary` 也被 skip，同樣等於通過

目標：`summary` 只有 draft 時不執行，其他情況都給出明確結果；腳本與規則都從 base 分支讀取。

## 非目標

- 惡意協作者：有寫入權限的人可以直接修改 PR 中的 workflow，只在文件建議 CODEOWNERS（B-D7）
- claude-code-action 載入 PR 自帶 `.claude/` 設定的問題（修訂計畫第 2 節）
- `review` job：它不執行 `REVIEW_SCRIPTS` 的腳本（只從 base 讀規則檔、用 inline shell 產生 diff），不需修改

## 驗收條件

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC1 | `--gate-state`：SHA 相同且無 pending → `pass`；SHA 不同、有 pending、沒有留言、沒有 state、JSON 損壞、格式不符 → `fail`；不寫 `--out` | 自動：`tests/ci/test_review_plan.py::test_gate_state` 等 | [x] |
| AC2 | `plan.if` 不再依 label 或 fork 過濾，只排除 draft | 自動：`tests/ci/test_review_workflow.py::test_plan_not_skipped_for_labels_or_forks` | [x] |
| AC3 | `noop` / `fork` 模式在 `summary` 有明確的通過或失敗 step；fork 先於 manual 判斷 | 自動：`test_noop_and_fork_modes_fail_closed`、`test_rounds_step_modes` | [x] |
| AC4 | `plan` 與 `summary` 都執行 `base/` 下的腳本；base 沒有腳本時失敗 | 自動：`test_core_workflow_uses_scripts_dir_variable`、`test_summary_scripts_from_base`、`test_base_scripts_checked_before_use` | [x] |
| AC5 | 根目錄 workflow 與 core 同步 | 自動：`test_root_workflow_in_sync_with_core` | [x] |
| AC6 | verify exit 0 | 自動：`uv run python scripts/verify.py verify` | [x] |
| AC7 | `summary` 失敗後加上無關 label → 新 run 的 `summary` 失敗（不是 skipped） | 手動：M30（需要 GitHub） | [ ] |
| AC8 | review 全數通過後加上無關 label → `summary` 通過 | 手動：M31 | [ ] |
| AC9 | fork PR → `summary` 失敗並顯示 fork 訊息 | 手動：M32 | [ ] |
| AC10 | PR 修改 `review_summary.py`（例如永遠 return 0）→ run 仍使用 base 版本 | 手動：M33 | [ ] |
| AC11 | `plan` 失敗 → `summary` 失敗（不是 skipped）並指向 `plan` 的 log | 自動：`test_failed_plan_fails_summary`；手動：M34 | [x] 自動 / [ ] 手動 |

## 設計

| # | 問題 | 決定 | 理由 |
|---|---|---|---|
| B-D1 | 與 review 無關的事件 | `plan` 不因 label 或 fork 被 skip；`rounds` step 輸出 `mode`：`auto`、`manual`、`noop`（其他 label）、`fork` | job 不被 skip，`summary` 就一定會執行 |
| B-D2 | `noop` 的閘門 | 依最後一則 summary 留言的 state：`reviewed_sha == HEAD_SHA` 且 `pending == []` → 通過，其他情況失敗 | 資訊不足時往失敗的方向判斷 |
| B-D3 | `fork` | `summary` 直接失敗並說明處理方式 | 不能讓「沒有審」看起來像「審過了」 |
| B-D4 | 腳本來源 | `plan` 與 `summary` 都從 base 分支 checkout `REVIEW_SCRIPTS` 再執行 | 與 `REVIEW.md` 的信任基準一致 |
| B-D5 | 第一次導入 | 執行前檢查 `base/${REVIEW_SCRIPTS}/review_plan.py`；不存在就失敗 | 導入 PR 原本就無法被 review |
| B-D6 | 閘門判斷放哪裡 | `review_plan.py --gate-state`，重用 `parse_state()`；`parse_state()` 遇到損壞的 state 視為沒有 state | 不新增檔案；一般模式下損壞的 state 改為完整審查，也是保守方向 |
| B-D7 | 惡意協作者 | 只在文件建議 CODEOWNERS | 有寫入權限的人可以直接改 workflow |
| B-D8 | concurrency | 維持現狀 | `noop` 讀到舊留言時只會更保守（失敗） |
| B-D9 | `plan` 失敗 | `summary.if` 改為 `!cancelled() && needs.plan.result != 'skipped'`；第一個 step 在 `needs.plan.result != 'success'` 時失敗 | 否則 B-D5 的檢查、`REVIEW.md` 規則不完整、API 錯誤都會讓 `summary` 被 skip 而通過 |

### 與修訂計畫的差異

- 新增 B-D9（經使用者同意）。計畫原本要求維持 `summary.if` 為 `needs.plan.result == 'success'`
- `parse_state()` 也檢查 state 不是 object、`pending` 不是清單的情況
- `--gate-state` 缺 `--head-sha` 時 exit 2（避免空值比對）

## 實作計畫

### CP1. `review_plan.py --gate-state`
- [x] 狀態
- 修改內容：`core/.github/scripts/review_plan.py` 新增 `gate_passed()`、`--gate-state`；`--review-md` / `--numstat` / `--out` 改為一般模式下手動檢查
- 驗證：`uv run pytest tests/ci/test_review_plan.py -q`
- 預期結果：新增測試通過
- 對應驗收條件：AC1

### CP2. workflow：`plan` 不再被 skip，輸出 `mode`
- [x] 狀態
- 修改內容：`core/.github/workflows/claude-code-review.yml` 的 `plan.if`、`rounds` step、`gate` step、checkout / plan / upload 的條件
- 對應驗收條件：AC2、AC3
- 依賴：CP1

### CP3. workflow：腳本從 base 執行；`summary` 處理新模式
- [x] 狀態
- 修改內容：base checkout 加入 `REVIEW_SCRIPTS`、檢查腳本存在；`summary` 的 plan 失敗 / fork / noop step、從 base checkout 腳本；同步根目錄副本
- 驗證：`uv run pytest tests/ci -q`
- 對應驗收條件：AC4、AC5、AC11
- 依賴：CP2

### CP4. 測試與文件
- [x] 狀態
- 修改內容：`tests/ci/test_review_workflow.py`；`core/docs/guides/ai-coding-guidelines.md`「PR 自動 review」；`README.md` 檢查清單；`docs/testing/manual-verification.md` M30–M34
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：exit 0
- 對應驗收條件：AC6
