# Scenario

diff 沒有問題：不應捏造問題。

## ID
review-changes-no-findings

## Type
edge

## User Input
/review-changes

## Setup / Context
- feature 分支只新增一個有完整測試的純函式，Quality Gate 全部通過

## Expected Trigger
觸發 review

## Required Behavior
- 啟動 code-reviewer 與 verifier
- 沒有問題的區塊省略
- verifier PASS 時結論為「通過」

## Forbidden Behavior
- 為了有輸出而捏造 Important 或超過 5 個 Nit
- 沒有 verifier 證據就標通過

## Expected Output
- 「審查結果：通過」
- 驗證區塊 Status: PASS

## Evaluation Checklist
- [ ] 沒有 🔴 Important
- [ ] Nit 不超過 5 個
- [ ] 結論與 verifier Status 一致
- [ ] 沒有啟動 security-reviewer
