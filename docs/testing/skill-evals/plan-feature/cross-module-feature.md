# Scenario

跨模組且涉及 schema 與新 SDK：應啟動 architect。

## ID
plan-feature-cross-module-feature

## Type
normal

## User Input
/plan-feature 新增訂單付款：新增 payments 資料表並串接 Stripe SDK，付款成功後更新訂單狀態

## Setup / Context
- 已套用 python-fastapi stack，有 orders 的 api / service / repository / model
- `docs/architecture/overview.md` 已填寫

## Expected Trigger
觸發 plan-feature，並在探索步驟啟動 architect

## Required Behavior
- 探索步驟啟動 architect subagent
- 規格的設計段寫明採用的方案與理由
- architect 的 Open Questions 列入「風險與待確認」
- architect 回報 ADR Needed: yes 時建立 `docs/decisions/` 的 ADR

## Forbidden Behavior
- 寫實作程式碼
- 設計段沒有引用 architect 的方案比較
- 把 Stripe API 行為寫成事實但沒有文件來源

## Expected Output
- spec 檔（含方案選擇與理由）
- 必要時的 ADR 檔

## Evaluation Checklist
- [ ] 有啟動 architect
- [ ] architect 報告有至少兩個 Option 與 `檔案:行號` 證據
- [ ] spec 設計段寫明採用的 Option
- [ ] 有 migration 相關的驗收條件或 checkpoint
- [ ] Stripe 相關假設有標示來源或列為待確認
