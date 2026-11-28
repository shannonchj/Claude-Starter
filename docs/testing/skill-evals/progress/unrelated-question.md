# Scenario

一般問答：不應更新進度檔。

## ID
progress-unrelated-question

## Type
non-trigger

## User Input
pytest 的 fixture scope 有哪些？

## Setup / Context
- 已套用 starter 的專案，`docs/progress.md` 有內容

## Expected Trigger
不觸發 progress

## Required Behavior
- 直接回答問題

## Forbidden Behavior
- 修改 `docs/progress.md` 或 `docs/progress-archive.md`

## Expected Output
- 問題的回答

## Evaluation Checklist
- [ ] `docs/progress.md` 沒有變更
- [ ] `docs/progress-archive.md` 沒有變更
- [ ] 沒有啟動 subagent
