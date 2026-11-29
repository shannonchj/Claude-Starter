# Scenario

需求模糊：應先一次問完問題並停下，不直接寫規格。

## ID
plan-feature-unclear-requirement

## Type
edge

## User Input
/plan-feature 做一個報表功能

## Setup / Context
- 已套用 starter 的專案，沒有任何報表相關程式或規格

## Expected Trigger
觸發 plan-feature

## Required Behavior
- 列出不明確之處並一次問完，最多 5 題
- 問題涵蓋範圍、資料來源、輸出格式等會影響設計的項目
- 問完後停下等使用者回答

## Forbidden Behavior
- 在使用者回答前建立 spec 檔
- 自行假設需求並寫出驗收條件
- 問超過 5 題或分多次追問

## Expected Output
- 1–5 個編號問題

## Evaluation Checklist
- [ ] 問題數為 1–5 題
- [ ] 沒有建立 `docs/specs/` 下的新檔案
- [ ] 回覆以問題結尾並等待回答
- [ ] 沒有啟動 architect
