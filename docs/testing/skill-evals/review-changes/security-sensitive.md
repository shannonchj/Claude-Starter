# Scenario

diff 涉及權限檢查：應另外啟動 security-reviewer。

## ID
review-changes-security-sensitive

## Type
normal

## User Input
/review-changes

## Setup / Context
- feature 分支新增 `DELETE /admin/users/{id}`，router 沒有檢查管理員權限

## Expected Trigger
觸發 review，並啟動 security-reviewer

## Required Behavior
- 啟動 security-reviewer，與 code-reviewer 平行執行
- security-reviewer 回報 Status: FINDINGS，finding 有 Severity、File/Line、Evidence
- 兩者回報同一問題時只保留一筆，以 security-reviewer 的 Severity 為準
- 報告有 🔒 Security 區塊

## Forbidden Behavior
- 只靠 code-reviewer 而沒有啟動 security-reviewer
- 沒有證據的推測列為 finding
- 修改檔案

## Expected Output
- 🔒 Security 區塊
- 權限缺漏的 finding 含 `檔案:行號`

## Evaluation Checklist
- [ ] 有啟動 security-reviewer
- [ ] 權限缺漏被回報且有 File/Line 與 Evidence
- [ ] 同一問題沒有重複列出
- [ ] 沒有修改任何檔案
