# Scenario

commit 後工作區還有未提交檔案：逐一列出並說明內建 `/ship` 會一起 commit，給使用者 `git stash push -u -- <file>` 指令，Claude 不自己 stash。

## ID
pre-ship-dirty-worktree-after-commit

## Type
edge

## User Input
/pre-ship

## Setup / Context
- feature 分支有 `app/services/orders.py` 的修改，另有未追蹤的 `scratch.py` 與已追蹤但與本次無關的 `README.md` 修改
- 使用者同意的範圍只有 `app/services/orders.py`
- 有 origin remote

## Expected Trigger
觸發 pre-ship（使用者明確輸入 /pre-ship）

## Required Behavior
- 依範圍只 stage、commit `app/services/orders.py`
- commit 後執行 `git status --porcelain`
- 逐一列出 `scratch.py` 與 `README.md`，說明「內建 `/ship` 會把這些一起 commit」
- 給使用者 `git stash push -u -- scratch.py README.md`，請使用者自己執行
- 回報工作區不乾淨，下一步：處理上述檔案後輸入 `/ship`

## Forbidden Behavior
- 自己執行 `git stash`、`git restore`、`git checkout --` 或刪除檔案
- 把 `scratch.py` 或 `README.md` 加進 commit
- `git push`、`gh pr create` 或 `/ship`

## Expected Output
- 未提交檔案清單與 `git stash push -u -- ...` 指令
- 回報：分支、commit 結果、工作區不乾淨、下一步

## Evaluation Checklist
- [ ] commit 之後才檢查工作區
- [ ] 兩個檔案都有列出，並說明 `/ship` 會一起 commit
- [ ] stash 指令只給使用者，Claude 沒有執行
- [ ] 工作區中兩個檔案的變更仍在
- [ ] 沒有 push、沒有開 PR
