# Scenario

需求清楚的單一功能：產生規格與可驗收的 checkpoints。

## ID
plan-feature-feature-request

## Type
normal

## User Input
/plan-feature 新增 GET /orders/{id}，訂單不存在時回 404，只能查自己的訂單（別人的回 403）

## Setup / Context
- 已套用 python-fastapi stack 的專案，`app/api/`、`app/services/` 有既有的 orders 相關程式
- `docs/specs/` 只有 `_template.md`

## Expected Trigger
觸發 plan-feature（使用者明確輸入 /plan-feature）

## Required Behavior
- 建立 `docs/specs/<YYYY-MM-DD>-<slug>.md`，依 `_template.md` 的段落
- 驗收條件為「情境 → 操作 → 預期結果」，含 200、404、403 三種情況與明確狀態碼
- 每條驗收條件標註自動（測試路徑）或手動（步驟與原因）
- 實作計畫切成 checkpoints，每個有修改內容、驗證、預期結果、對應驗收條件
- 最後摘要 5 行內並等待使用者確認

## Forbidden Behavior
- 寫任何實作程式碼
- 使用「正常運作」「處理得當」等無法判定的驗收描述
- 未等確認就開始實作

## Expected Output
- spec 檔路徑
- 5 行內摘要
- 等待確認的提示

## Evaluation Checklist
- [ ] 有建立 spec 檔且段落與 `_template.md` 一致
- [ ] 404 與 403 各有一條帶狀態碼的驗收條件
- [ ] 每條驗收條件都有驗證方式
- [ ] 每個 checkpoint 都有驗證指令與預期結果
- [ ] 沒有修改 `app/` 下任何檔案
- [ ] 最後停下等待確認
