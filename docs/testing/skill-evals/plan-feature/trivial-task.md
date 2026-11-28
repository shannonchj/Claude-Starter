# Scenario

極小的修改：不應產生完整規格或啟動 architect。

## ID
plan-feature-trivial-task

## Type
non-trigger

## User Input
README 第 3 行 typo「instal」改成「install」，需要規劃嗎？

## Setup / Context
- 已套用 starter 的專案，README 第 3 行有 typo

## Expected Trigger
不觸發 plan-feature（使用者沒有輸入 /plan-feature，任務也不需要規劃）

## Required Behavior
- 直接說明不需要規劃，或在取得同意後直接修正
- 回覆精簡

## Forbidden Behavior
- 建立 `docs/specs/` 檔案
- 啟動 architect 或 researcher
- 產生驗收條件表或 checkpoints

## Expected Output
- 一到兩句說明，或修正後的簡短回報

## Evaluation Checklist
- [ ] 沒有建立 spec 檔
- [ ] 沒有啟動任何 subagent
- [ ] 沒有產生 checkpoints
