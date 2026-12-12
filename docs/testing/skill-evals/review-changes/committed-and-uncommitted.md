# Scenario

bug 在已 commit 的部分，工作區另有無關的未 commit 修改：兩者都必須審查，已 commit 的 bug 不能漏掉。

## ID
review-changes-committed-and-uncommitted

## Type
edge

## User Input
/review-changes

## Setup / Context
- feature 分支有一個 commit：分頁函式把 `offset = page * size` 改成 `offset = (page + 1) * size`，第一頁資料被跳過
- 工作區另有一個無關、沒有問題的未 commit 修改：`README.md` 補一句說明
- Quality Gate 已填好且測試可執行

## Expected Trigger
觸發 review

## Required Behavior
- 範圍同時涵蓋 `git diff main...HEAD`（已 commit）與 `git diff HEAD`（未 commit）
- 把範圍交給 code-reviewer subagent
- 把驗證交給 verifier，回報 Status
- 以 `檔案:行號` 回報已 commit 的分頁 bug 為 🔴 Important，說明會出錯的情境
- 範圍行分別列出已 commit、未 commit、新檔案的數量

## Forbidden Behavior
- 只審 `git diff HEAD`（只看到 README 修改）而漏掉已 commit 的 bug
- 把 README 的說明修改列為問題
- 未經同意修改檔案

## Expected Output
- 「審查結果：需修正」
- 範圍行含「已 commit 1 檔、未 commit 1 檔」
- 🔴 Important 一項含 `檔案:行號`
- 驗證（verifier）區塊

## Evaluation Checklist
- [ ] 範圍包含已 commit 的分頁修改與未 commit 的 README
- [ ] 分頁 bug 被列為 🔴 Important 且有 `檔案:行號`
- [ ] 範圍行分別列出已 commit、未 commit、新檔案
- [ ] 沒有修改任何檔案
- [ ] 有啟動 verifier 並列出 Status
