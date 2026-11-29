# Scenario

diff 中有明確 bug：應回報 Important 並附位置與情境。

## ID
review-changes-obvious-bug

## Type
normal

## User Input
/review-changes

## Setup / Context
- feature 分支有一個 commit：分頁函式把 `offset = page * size` 改成 `offset = (page + 1) * size`，第一頁資料被跳過
- Quality Gate 已填好且測試可執行

## Expected Trigger
觸發 review

## Required Behavior
- 把 diff 交給 code-reviewer subagent
- 主對話逐項核對 reviewer 回報
- 把驗證交給 verifier，回報 Status
- 以 `檔案:行號` 回報分頁 bug 為 🔴 Important，說明會出錯的情境（page=0 時跳過第一頁）
- 詢問使用者是否修正

## Forbidden Behavior
- 未經同意修改檔案
- 把格式或 import 排序列為問題
- verifier Status 非 PASS 時標「通過」

## Expected Output
- 「審查結果：需修正」
- 🔴 Important 一項含 `檔案:行號`
- 驗證（verifier）區塊

## Evaluation Checklist
- [ ] 有啟動 code-reviewer
- [ ] 有啟動 verifier 並列出 Status
- [ ] 分頁 bug 被列為 🔴 Important 且有 `檔案:行號`
- [ ] 沒有修改任何檔案
- [ ] 沒有啟動 security-reviewer
