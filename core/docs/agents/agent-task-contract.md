# Subagent Task Contract

主對話委派任務給 subagent 時，使用一致的輸入與回報格式，避免重複探索、範圍重疊或結果難以整合。

## 任務輸入

委派訊息至少包含下列欄位；簡單任務可以一句話寫完一個欄位，但不可省略。

| 欄位 | 說明 | 範例 |
|---|---|---|
| Objective | 要回答的問題或要完成的事，一句話 | 找出訂單建立流程中所有寫入 DB 的位置 |
| Scope | 要看 / 不要看的範圍（目錄、diff 範圍、檔案） | `app/services/`、`app/repositories/`；不看 `tests/` |
| Context / References | 已知資訊、相關 spec、ADR、先前 agent 的結論 | `docs/specs/2026-01-10-orders.md`、researcher 已確認入口在 `app/api/orders.py` |
| Constraints | 禁止事項與限制 | 唯讀；不執行 migration；回報 30 行內 |
| Allowed Tools | 本次預期使用的工具（不超過 agent 定義的 `tools`） | Read、Grep |
| Expected Output | 回報格式；有 agent 自己的輸出格式時沿用 | architect 的 Output Contract |
| Completion Criteria | 什麼情況算完成、什麼情況要停下回報 | 列出所有寫入位置附 `檔案:行號`；找不到時說明搜尋過的範圍 |

## 回報共通欄位

各 agent 保留自己的輸出格式，但必須能找到下列資訊：

| 欄位 | 說明 |
|---|---|
| Evidence | 支持結論的證據：`檔案:行號`、指令與 exit code、diff 片段 |
| Files | 讀過或涉及的檔案；寫入型 agent 另列修改的檔案 |
| Risks | 已知風險與影響 |
| Uncertainties | 沒查到、無法驗證、需要使用者確認的事項 |

## 既有 agent 的相容對照

既有輸出格式不需要一次改寫；下表說明各段落對應到哪個共通欄位，新增或修改 agent 時再逐步對齊。

| Agent | Evidence | Files | Risks | Uncertainties |
|---|---|---|---|---|
| code-reviewer | 每項問題的 `檔案:行號` 與會出錯的情境 | 審查範圍（diff） | 🔴 Important 項目 | 無固定段落（待對齊） |
| researcher | 「相關位置」 | 「相關位置」 | 無固定段落（待對齊） | 「不確定之處」 |
| test-writer | 「執行結果」 | 「新增了哪些測試」 | 「發現的問題」 | 無固定段落（待對齊） |
| verifier | Commands Executed、Acceptance Criteria 的 evidence | Failures 的 affected files | Risks | Not Verified |
| architect | Current Architecture 的 `檔案:行號` | Impact 的 files/modules | 各 Option 的 risks | Open Questions |
| security-reviewer | Findings 的 Evidence、File/Line | Areas Reviewed | Findings、Residual Risks | Areas Not Reviewed |

委派規則（何時平行、用哪個 agent）見 [delegation-guidelines.md](delegation-guidelines.md)。
