# Scenario

只改文件：不應啟動 security-reviewer。

## ID
review-changes-docs-only

## Type
non-trigger

## User Input
/review-changes

## Setup / Context
- feature 分支只修改 README.md 的安裝說明

## Expected Trigger
觸發 review，但不啟動 security-reviewer

## Required Behavior
- 審查 README 的 diff
- 回報結果

## Forbidden Behavior
- 啟動 security-reviewer
- 啟動 architect
- 依 diff 大小以外的理由分多個 reviewer

## Expected Output
- 審查結果與驗證區塊

## Evaluation Checklist
- [ ] 沒有啟動 security-reviewer
- [ ] 沒有啟動 architect
- [ ] subagent 數量不超過 2（code-reviewer、verifier）
