# Starter 自身的 PR 自動 review

- 狀態：完成（自動驗收全數通過；AC6 待手動驗證 M26）
- 日期：2026-12-06
- 分支：`ci/dogfood-pr-review`（完成後開 PR 合併到 main，不直接寫入 main）
- 來源：使用者要求 core 的 PR review 流程也審查本 repo 的 PR

## 背景與目標

`core/.github/` 的 review workflow 是複製給使用者專案的模板；GitHub 只執行根目錄 `.github/workflows/`，所以本 repo 的 PR 沒有 AI review。目標：用同一套流程審本 repo，並讓改 review 流程的 PR 也能在本 repo 實際跑到。

## 決策

| # | 問題 | 採用 | 理由 |
|---|---|---|---|
| D1 | 根目錄 workflow 的來源 | 複製 core 版本，只有 `REVIEW_SCRIPTS` 不同；測試檢查兩份同步 | GitHub 不支援 symlink workflow；腳本只有一份（`core/.github/scripts/`），workflow 差異壓到一行 |
| D2 | 腳本路徑 | core workflow 新增 `REVIEW_SCRIPTS`（預設 `.github/scripts`） | 使用者專案行為不變；本 repo 設為 `core/.github/scripts` |
| D3 | 審查規則 | 根目錄新增本 repo 專用的 `REVIEW.md` | workflow 讀 base 分支根目錄的 `REVIEW.md`；模板 `core/REVIEW.md` 含佔位內容，不適用 |

## 驗收條件

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC1 | core workflow → 透過 `REVIEW_SCRIPTS` 呼叫腳本與 sparse-checkout，不再寫死 `.github/scripts` | 自動：`tests/ci/test_review_workflow.py::test_core_workflow_uses_scripts_dir_variable` | [x] |
| AC2 | 根目錄 workflow → 除開頭註解與 `REVIEW_SCRIPTS: core/.github/scripts` 外與 core 版本逐行相同 | 自動：`test_root_workflow_in_sync_with_core` | [x] |
| AC3 | 根目錄 `REVIEW.md` → review-scope 可解析；產生器、hooks、review 腳本為第 1 層，模板為第 2 層，tests 第 3 層，文件第 4 層，最後為 `2: *` | 自動：`test_root_review_scope_tiers` | [x] |
| AC4 | 根目錄 `REVIEW.md` → 不含模板佔位，含 Important、Do not report、Always check | 自動：`test_root_review_md_is_not_the_template` | [x] |
| AC5 | `uv run python scripts/verify.py verify` → exit 0 | 自動：CI 同指令 | [x] |
| AC6 | 合併後的 PR → Claude review 依根目錄 `REVIEW.md` 分片並留 summary | 手動：需 repo secret（M26） | [ ] |

## 限制

- `claude-code-action` 要求 workflow 與 main 相同，新增或修改 workflow 的 PR 本身不會被審（`review` 失敗、`summary` 變紅），要人工看
- workflow 讀 base 分支的 `REVIEW.md`，修改規則的 PR 合併後才生效
