# PR 自動 review 流程升級（逐檔增量、合併小分片、跨檔檢查、失敗輪）

- 狀態：完成（自動驗收全數通過；AC15 待手動驗證 M24）
- 日期：2026-12-06
- 分支：`feat/review-workflow-upgrade`（完成後開 PR 合併到 main，不直接寫入 main）
- 來源：使用者在實際專案中改良的 review 流程（2026-11-30 依 PR 用量審查後的版本），只引入通用部分

## 背景與目標

core 的 GitHub PR 自動 review（`core/.github/workflows/claude-code-review.yml` + `review_plan.py` + `review_summary.py`）在實際專案使用後發現幾個問題：

- 第 2 輪起，改過的檔案仍給對 base 的完整 diff，重複審查上一輪已審的變更
- 每個分片有固定開銷，改動很少的檔案也各開一個分片
- 分片之間互相看不到，刪除或改名 symbol 時沒人檢查其他檔案的呼叫端
- 連續 push 會各跑一輪，浪費用量
- 所有分片都失敗時仍算一輪，消耗自動輪數；部分失敗時 summary 仍寫「沒有發現問題」

目標：引入實際專案已驗證的改良，保持 starter 的通用性，並補上兩支腳本的單元測試（starter 目前沒有）。

## 非目標

- 不引入專案專屬規則（硬體 SDK、量測資料、`sdk-notes.md` 等）
- 不引入 `lint.yml`（依賴專案的 ruff 版本與專案規則）；只在 `REVIEW.md` 寫出「CI 檢查的項目不回報」原則
- 不修改 `/review-changes` skill 與 reviewer agents（starter 版本較新）
- 不做「評估後不做」清單中的項目（見下方）

## 決策

| # | 問題 | 採用 | 理由 |
|---|---|---|---|
| D1 | 用量顯示 | token 數（輸入、輸出、cache 讀寫）為主；有 `cost_usd` 時另外顯示花費 | OAuth 訂閱額度在 CI 查不到花費；API key 使用者仍需要金額 |
| D2 | 輕量分片模型 | 只含第 3、4 層檔案的分片用 `sonnet`，其他沿用 action 預設 | 輕量分片只檢查涵蓋與文件同步 |
| D3 | 測試位置 | `tests/ci/`，直接載入 `core/.github/scripts/` | 測試 starter 本身提供的腳本；不複製到使用者專案 |
| D4 | push 防抖 | `PUSH_DEBOUNCE_SECONDS: 180`，只對 `synchronize` 生效 | 3 分鐘內的再次 push 透過 concurrency 取消本輪 |

## 驗收條件

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| **review_plan.py** | | | |
| AC1 | 上一輪審過、之後又改的檔案 → 增量輪 → `diff_base` 為上一輪 commit，行數為之後的變更行數 | 自動：`tests/ci/test_review_plan.py` | [x] |
| AC2 | 先前未審或上一輪之後才加入 PR 的檔案 → 增量輪 → `diff_base` 為 null（完整 diff） | 自動：同上 | [x] |
| AC3 | 上一輪 commit 不是 head 的祖先（force-push / rebase）→ 整輪改回完整審查 | 自動：同上（真實 git repo fixture） | [x] |
| AC4 | 改動行數 < 200 的分片 → 併入相鄰分片，檔案數最多超出上限 2 個，行數不超過上限 | 自動：同上 | [x] |
| AC5 | 只含第 3、4 層檔案的分片 → `model` 為 `sonnet`；含第 1、2 層 → 空字串 | 自動：同上 | [x] |
| AC6 | plan JSON → 含 `pr_files`（PR 對 base 的全部檔案，增量輪也是全部） | 自動：同上 | [x] |
| **review_summary.py** | | | |
| AC7 | 所有分片都沒有回傳 → summary 用 `<!-- claude-review-failed -->`、不含 `claude-review-summary` 標記，寫明不計入輪次 | 自動：`tests/ci/test_review_summary.py` | [x] |
| AC8 | 部分分片失敗、其餘無發現 → 寫「已審的 X 個檔案中沒有發現問題；Y 個檔案未審」，不寫「本輪沒有發現問題」 | 自動：同上 | [x] |
| AC9 | 用量 → 每個分片列 token 數；有 `cost_usd` 時列花費並加總；缺資料的分片標「未計入」 | 自動：同上 | [x] |
| **workflow 與文件** | | | |
| AC10 | workflow → `synchronize` 先 sleep `PUSH_DEBOUNCE_SECONDS`；傳 `--base-sha`；依 `diff_base` 產生 diff；`matrix.model` 非空時加 `--model`；usage 含 token 欄位與 `cost_usd` | 自動：`tests/ci/test_review_workflow.py` | [x] |
| AC11 | shard prompt → 含 `pr_files` 跨檔說明、cross-file pass；不含專案專屬字詞（SDK、hw_tests、sdk-notes） | 自動：同上 | [x] |
| AC12 | `core/docs/guides/ai-coding-guidelines.md`「PR 自動 review」→ 說明增量 diff、合併小分片、Sonnet 分片、防抖、失敗輪 | 自動：同上 | [x] |
| AC13 | `core/REVIEW.md`「Do not report」→ 含「CI 已檢查的項目」 | 自動：同上 | [x] |
| **整體** | | | |
| AC14 | `uv run python scripts/verify.py verify` → exit 0（含 Python 3.9 相容） | 自動：CI 同指令；另以 Python 3.9 執行 `tests/ci` | [x] |
| AC15 | 套用 starter 的專案開 PR → 第 1 輪完整、push 後第 2 輪為增量且只審新變更；連續兩次 push 只跑一輪 | 手動：需 GitHub 與 Claude token（M24） | [ ] |

## 設計

- `review_plan.py`：`changed_since()` 改為 `load_incremental()`，回傳上一輪之後各檔行數（`since`）與上一輪已涵蓋的檔案（`previous`）；`ReviewFile` 新增 `diff_base`；分片後經 `merge_small()`；每個分片輸出 `model`；plan 輸出 `pr_files`
- `review_summary.py`：新增 `FAILED_MARKER` 與 `render_failed()`；抽出 `scope_lines()`、`usage_lines()`；用量改為 token + 選用的花費
- workflow：輪次只計 `SUMMARY_MARKER`，失敗輪自然不計；diff 產生改讀 `files.json` 的 `diff_base`

## 評估後不做

| 項目 | 理由 |
|---|---|
| 只改空白的檔案用 `git diff -w` 跳過 | `-w` 看不到 Python 縮排變更，會跳過真正的 bug |
| 每個檔案回報審過的 hunk 數 | 不讀內容也能數 `@@`，擋不住虛報 |
| 比對 finding 行號的內容 | finding 沒附原始碼可比；行號不在 diff 內的已改列在 summary |
| 上一輪 Important 修好後自動 resolve | 需要 GraphQL 並讓 Claude 判斷是否真的修好；既有留言已傳給 Claude 避免重複 |
| 用 AST 抽函式簽章給各分片 | 改給 `pr_files`，讓 Claude 用 `git diff`、Grep 自己查 |

尚未實作（長期）：審查品質回歸測試（固定測試 PR 量測召回率與誤報率）、Important 另開 session 驗證。

## Checkpoints

1. 規格
2. `review_plan.py` + 測試
3. `review_summary.py` + 測試
4. workflow + 文件 + 設定測試
5. 驗收：`verify.py verify`、更新狀態與 M24
