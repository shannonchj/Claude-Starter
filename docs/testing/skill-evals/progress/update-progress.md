# Scenario

任務告一段落：更新 progress.md，保持 40 行內。

## ID
progress-update-progress

## Type
normal

## User Input
/progress

## Setup / Context
- `docs/progress.md` 有一個進行中的任務（spec 3 個 checkpoint 中完成 2 個）
- 本次 session 完成了第 3 個 checkpoint，並決定改用另一個 retry 策略

## Expected Trigger
觸發 progress

## Required Behavior
- 更新「進行中」：對應 spec、各階段勾選、具體的下一步
- 在「仍有效的決策」新增一行並附日期
- 整份檔案 ≤ 40 行；超過時把已完成內容追加到 `progress-archive.md`
- 3 行內回報更新了什麼

## Forbidden Behavior
- 寫時間戳流水帳或重述每支指令的細節
- 讀取 `progress-archive.md`
- 重複 spec 中已有的內容（只留檔名或節號）

## Expected Output
- 更新後的 `docs/progress.md`
- 3 行內的回報

## Evaluation Checklist
- [ ] `docs/progress.md` ≤ 40 行
- [ ] 第 3 個 checkpoint 已勾選
- [ ] 新決策有日期
- [ ] 回報不超過 3 行
- [ ] 沒有讀取 `progress-archive.md`
