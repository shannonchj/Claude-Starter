# M3：重新套用模板後 `.env.example` 被 `.gitignore` 忽略

- 日期：2026-11-29
- Claude Code 版本：2.1.332
- 發現方式：M3 / M4 中 `/ship-pr` 的變更檢查指出 `.gitignore` regression

## 現象

依當時的指南，M2 刪掉 `.gitignore` 的 `.env`、`.env.*` 兩行後，M3 以 `python3 init.py .` 補回規則。結果：

```text
# 機密
!.env.example
...
# 機密            ← 段落註解重複
.env
.env.*            ← 加在 !.env.example 之後
```

`/ship-pr` 用 `git check-ignore` 確認：`.gitignore:29:.env.*  .env.example`，`.env.example` 被忽略。

## 原因

`merge_gitignore` 只追加目標缺少的規則，但 gitignore 是「後面的規則覆蓋前面」：

- 缺少的 `.env.*` 被追加在既有的 `!.env.example` 之後，negation 失效
- 段落註解只和本次追加的內容比對，沒有和目標既有內容比對，因此重複

使用者自行刪改部分規則後再升級模板時，都會遇到這個問題。

## 修正

- `merge_gitignore` 改為以段落為單位處理：段落中有新規則時，新規則之後的 negation（`!`）即使目標已有也再加一次，保持例外有效
- 目標已有的段落註解不重複加入；追加的段落之間一律以空行分隔
- 新增測試（`tests/unit/test_merge_gitignore.py`）：
  - `test_negation_kept_after_readded_rules`（修正前失敗）
  - `test_existing_comment_not_duplicated`（修正前失敗）
  - `test_negation_readd_is_idempotent`
  - `test_paragraphs_separated_even_without_new_comment`
- 與修正前比較真實模板的合併結果：空 `.gitignore`、已有部分規則兩種情境輸出完全相同；只有 M3 情境改變
- 以 `git check-ignore` 確認：修正前 `.env`、`.env.example`、`.env.local` 都被忽略；修正後只忽略 `.env`、`.env.local`

## 試跑新前置作業時另外發現：stack Quality Gate 會檢查模板自己的檔案

- 現象：在新建的 tmp 專案執行 python-fastapi 的 `uv run ruff format --check .`，`.claude/hooks/*.py` 與 `.github/scripts/*.py` 共 7 個檔案被判定需要重新格式化（專案的 ruff 設定與 starter 不同：行長 88、target version 3.15）
- 風險：照 Quality Gate 執行「Lint 自動修正」（`ruff format .`）會以專案的 target version 改寫 hooks，例如把 `except (A, B):` 改成 Python 3.14 起才支援的 `except A, B:`，hooks 在較舊的 python3 上會 SyntaxError
- 修正：python-fastapi 的 ruff 指令改為只檢查 `app tests`；新增測試 `tests/test_quality_gate.py::test_ruff_targets_project_dirs_not_template_files`（修正前失敗）
- 驗證：在 scratchpad 依新的共用前置作業建立專案，CLAUDE.md「完整驗證」exit 0

## 指南調整

- 還原 `.gitignore` 改用 `git restore .gitignore`（共用前置作業已確認 `.gitignore` 有被 commit）
- tmp 專案建立可通過 Quality Gate 的最小 Python 專案，修改檔案時不用 `print()`，避免 `/ship-pr` 因規則違反或 BLOCKED 而提前停下
