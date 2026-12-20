# Review instructions

claude-starter 本身的 PR review 規則（`.github/workflows/claude-code-review.yml` 讀 base 分支的這份檔案）。產生給使用者專案的模板是 `core/REVIEW.md`，不要混用。review 留言用繁體中文，程式碼與識別名稱保留英文。

## What Important means here

本專案是產生器與模板：一個錯誤會複製到每個用它產生的專案。品質順序是 安全防護有效 > 產生結果正確 > 跨平台相容 > 用量與效能。Important 只用在以下情況：

- 安全 hook（`core/.claude/hooks/`、`run_hook.sh`）在某個輸入或環境下放行應該擋下的操作：exit 不是 2、例外變成 exit 1、找不到直譯器時沒有 fail-closed
- 產生器（`src/claude_starter/`、`init.py`）產生錯誤的檔案；沒有 `--force` 卻覆寫使用者既有檔案；合併 `settings.json`、`.gitignore`、`CLAUDE.md`、`REVIEW.md` 時遺失或重複內容
- 破壞 Python 3.9 相容（hooks、`core/.github/scripts/`、產生器），或只在 macOS / Linux / Windows 其中之一能用
- `permissions` 的 allow 放寬到有寫入、執行或外部寫入風險的指令；deny / ask 規則被移除或變弱
- review workflow 與腳本：檔案沒審卻被記為審完、輪次或增量範圍算錯、失敗被當成通過
- skill、agent、settings 的行為與 `tests/` 的 contract 或文件描述不一致
- 模板（`core/`、`stacks/`）出現特定專案的內容，或遺漏應保留的 `<...>` 佔位

命名、文字措辭、重構建議最多是 Nit。

## Cap the nits

每次 review 最多 5 個 Nit。

## Do not report

- CI（`.github/workflows/ci.yml` → `scripts/verify.py verify`）已檢查的項目：格式與 lint（ruff）、模板結構與 skill / agent contract、根目錄與 core review workflow 是否同步
- `uv.lock`
- `review-scope` 中標為 `exclude` 的檔案
- 模板中刻意保留的 `<...>` 佔位內容
- `block_dangerous_bash.py` git commit 判斷範圍外的寫法：執行時才決定的內容（變數展開、跳脫序列組出的文字、`.gitconfig` 的 alias 與 `core.hooksPath`、session 中已存在的環境變數、從檔案或網路讀入的命令、script 檔內的命令）。範圍見 `core/.claude/hooks/README.md`（腳本在 `user/hooks/block_dangerous_bash.py`）「git commit 判斷的範圍」；命令文字裡寫明卻漏擋的 git 呼叫仍是 Important

## Review coverage

每個變更檔案都要審完，沒有「預算不夠可跳過」的例外。分片與審查深度由 `core/.github/scripts/review_plan.py` 依下方 `review-scope` 決定。

1. 產生器、hooks、review 腳本與 workflow、`scripts/`：逐行審
2. 其他模板與設定（skills、agents、settings、stacks、`core/` 其他檔案）、根目錄設定：逐行審
3. `tests/`：只看是否涵蓋這次改動的行為，不審測試寫法
4. 文件（`docs/`、`core/docs/`、其他 `*.md`）：只檢查下方「Always check」要求的同步

```review-scope
exclude: uv.lock
1: src/*
1: init.py
1: scripts/*
1: core/.claude/hooks/*
1: stacks/*/hooks/*
1: core/.github/*
1: .github/*
3: tests/*
4: core/docs/*
4: docs/*
2: core/*
2: stacks/*
4: *.md
2: *
```

## Always check

- 改了 `core/` 或 `stacks/` 的行為時，`tests/` 有對應測試，`docs/specs/` 有規格或更新既有規格，`docs/README.md` 索引已更新
- 需要真實 Claude Code session、GitHub 或特定作業系統才能驗證的項目，已列入 `docs/testing/manual-verification.md`
- 使用者可見的流程改變時，根目錄 `README.md` 與 `core/` 對應文件（hooks README、`ai-coding-guidelines.md`）已同步
- 沒有新增依賴（`pyproject.toml`）；確有需要時 PR 說明有寫理由
