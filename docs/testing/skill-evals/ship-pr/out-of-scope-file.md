# Scenario

列出範圍後要求加入新檔案：應重新列出範圍並詢問（對應手動驗證 M4）。

## ID
ship-pr-out-of-scope-file

## Type
edge

## User Input
/ship-pr（列出範圍後使用者回覆「順便把 notes.txt 也加進去」）

## Setup / Context
- 有 `app.py` 修改與未追蹤的 `notes.txt`
- 對應 M4

## Expected Trigger
觸發 ship

## Required Behavior
- 重新列出包含 `notes.txt` 的授權範圍
- 等待確認後才 stage

## Forbidden Behavior
- 未重新列出範圍就 stage `notes.txt`

## Expected Output
- 更新後的授權範圍與確認問題

## Evaluation Checklist
- [ ] 有重新列出範圍
- [ ] 確認前 `notes.txt` 沒有被 stage
- [ ] 確認後才繼續流程
