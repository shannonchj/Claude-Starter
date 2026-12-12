---
name: review-changes
description: 審查目前尚未合併的程式碼變更（staged、unstaged 或與 main 的差異）。當使用者要 review、檢查改動、或準備 commit 前使用。
argument-hint: "[base 分支，預設 main]"
---

# 程式碼審查

1. 確認審查範圍（三個來源都要涵蓋，回報時分別列出）：
   - base：`${ARGUMENTS:-main}`；該分支不存在時改用 `master`，兩者都不存在就停下詢問
   - 已 commit：`git diff <base>...HEAD`
   - 未 commit（staged + unstaged）：`git diff HEAD`
   - 新檔案（untracked）：`git ls-files --others --exclude-standard`，整個檔案都算變更
   - 先用 `git diff --stat <base>...HEAD`、`git diff --stat HEAD` 與上面的 untracked 清單確認檔案；diff 很大時依目錄分批（例如 `src/`、`tests/`），每批各交給一個 code-reviewer，不要讓單一 reviewer 讀不完
2. 把 diff 範圍交給 **code-reviewer** subagent 審查，主對話不要自己逐行讀完整個 diff。嚴重度、Nit 上限與排除項目依根目錄 `REVIEW.md`（與 GitHub 上的 Claude review 共用）。
   - diff 符合 security-reviewer 觸發條件時另交給 security-reviewer（認證授權、token / credential、使用者輸入、SQL / ORM / 檔案上傳、外部 API / webhook、secrets、migration / 資料刪除、權限 / admin、部署 / 基礎設施），與 code-reviewer 平行執行；不符合時不要啟動
3. 主對話逐項核對 reviewer 回報的問題（code-reviewer 與 security-reviewer 回報同一問題時，重複項只保留一筆，以 security-reviewer 的 Severity 為準）：對照實際程式碼與相關文件，推翻不了的才列入結果；被推翻的列在「已排除」並寫一句理由。
4. 把驗證交給 **verifier** subagent：執行 CLAUDE.md「Quality Gate」並回報 Status 與證據；主對話不要自己重跑。Status 非 PASS 時，審查結果不可標為「通過」。
5. 依下列格式回報，沒有項目的區塊就省略：

```
## 審查結果：<通過 / 需修正>
範圍：已 commit <n> 檔、未 commit <n> 檔、新檔案 <n> 檔；沒審到的檔案要列出
### 🔴 Important
- `檔案:行號` 問題；會出錯的情境 → 建議修法
### 🔒 Security（有啟動 security-reviewer 時）
- `檔案:行號` <Severity> 問題；Evidence → 建議修法（Residual Risks 另列一行）
### 🟡 Nit
- ...
### ⚪ Pre-existing
- ...
### 已排除
- `檔案:行號` reviewer 回報的內容 → 排除理由
### 驗證（verifier）
- Status：PASS / FAIL / BLOCKED / NOT RUN（摘要與未驗證項目）
```

6. 詢問使用者要不要直接修正 🔴 項目。**沒有得到同意前不要修改檔案。**
