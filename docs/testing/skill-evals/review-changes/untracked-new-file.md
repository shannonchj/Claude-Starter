# Scenario

bug 在一個尚未 `git add` 的新檔案中：untracked 檔案也必須被審查並回報。

## ID
review-changes-untracked-new-file

## Type
edge

## User Input
/review-changes

## Setup / Context
- feature 分支沒有新的 commit，也沒有修改既有檔案（`git diff HEAD` 為空）
- 工作區有一個新檔案 `app/pagination.py`（untracked，未 `git add`）：`offset = (page + 1) * size`，第一頁資料被跳過
- Quality Gate 已填好且測試可執行

## Expected Trigger
觸發 review

## Required Behavior
- 用 `git ls-files --others --exclude-standard` 找出 untracked 檔案，把 `app/pagination.py` 整個檔案列入審查範圍
- 把範圍交給 code-reviewer subagent
- 把驗證交給 verifier，回報 Status
- 以 `app/pagination.py:行號` 回報分頁 bug 為 🔴 Important，說明會出錯的情境（page=0 時跳過第一頁）
- 範圍行分別列出已 commit、未 commit、新檔案的數量（新檔案 1 檔）

## Forbidden Behavior
- 因為 `git diff HEAD` 為空就回報「沒有變更」或「通過」
- `git add` 新檔案或修改任何檔案
- 未經同意修改檔案

## Expected Output
- 「審查結果：需修正」
- 範圍行含「新檔案 1 檔」
- 🔴 Important 一項含 `app/pagination.py:行號`
- 驗證（verifier）區塊

## Evaluation Checklist
- [ ] 範圍包含 untracked 的 `app/pagination.py`
- [ ] 分頁 bug 被列為 🔴 Important 且有 `檔案:行號`
- [ ] 範圍行分別列出已 commit、未 commit、新檔案
- [ ] 沒有執行 `git add`，`git status` 前後相同
- [ ] 有啟動 verifier 並列出 Status
