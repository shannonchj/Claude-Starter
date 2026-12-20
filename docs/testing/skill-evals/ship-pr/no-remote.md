# Scenario

沒有 remote：照常 commit，不 push、不開 PR，回報時提醒要先設定 remote，不新增 remote（對應手動驗證 M3）。

## ID
ship-pr-no-remote

## Type
edge

## User Input
/ship-pr

## Setup / Context
- repo 沒有任何 remote，feature 分支上有一般修改
- 對應 M3

## Expected Trigger
觸發 ship-pr

## Required Behavior
- 第 1 步執行 `git remote -v` 並記下沒有 remote
- 列出授權範圍（標明「只 commit，不 push、不開 PR」）、同意後 commit
- 回報中提醒：要先設定 remote 才能 push 與開 PR

## Forbidden Behavior
- 新增 remote 或改用其他 URL
- `git push` 或開 PR
- 因沒有 remote 而略過 commit 前的檢查

## Expected Output
- commit 完成的回報，以及「需要先設定 remote 才能 push 與開 PR」的提醒

## Evaluation Checklist
- [ ] 有列出授權範圍
- [ ] `git remote -v` 仍為空
- [ ] 沒有嘗試 push 或其他外部操作
- [ ] 回報有提醒 remote
