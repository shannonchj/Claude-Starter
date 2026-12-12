# Hook 的 git commit 判斷改用 shlex tokenize

- 狀態：完成（自動驗收全數通過；AC13–AC14 待手動驗證 M27–M28）
- 日期：2026-12-12
- 分支：`feat/block-commit-on-main`（PR #13）
- 來源：PR #13 第 1–5 輪 review。每補一種 git 寫法（全域選項、引號值、`--namespace`、路徑呼叫 `/usr/bin/git`）就出現新的繞過，單一 regex 已無法收斂

## 背景與目標

`core/.claude/hooks/block_dangerous_bash.py` 原本用 regex 比對整條命令字串，判斷：

1. 在 main / master 上 `git commit`
2. `git commit` / `git push` 帶 `--no-verify`
3. `git commit -n`

本 repo 的 `.claude/hooks/pre_commit_gate.py` 也用 regex 判斷「這是不是 commit」。regex 不懂 shell 的引號、分隔符號與 git 的全域選項，導致繞過（漏擋）與誤判（heredoc 本文裡的 `git commit` 字樣觸發 gate）。

目標：這三個判斷與 gate 的觸發條件改成「先切 token、再判斷 git 子命令與參數」，由同一個解析函式提供。

## 非目標（第二階段，另開 PR）

- 其他 git 規則（push 到 main、force push、`HEAD:main` refspec、`reset --hard`、`clean -f`）與 `rm` 規則仍用 regex
- git alias、變數展開
- 不新增依賴；hook 仍是單一檔案

## 決策

| # | 問題 | 採用 | 理由 |
|---|---|---|---|
| D1 | 解析放哪裡 | `block_dangerous_bash.py` 的 `git_invocations()`；gate 用 `importlib` 載入（與載入 `guard_secrets.is_secret` 相同） | 規則只有一個擁有者；模板 hook 維持單檔、可獨立複製 |
| D2 | 切 token | `shlex.shlex(posix=True, punctuation_chars=";&\|()\n`")`、`whitespace` 不含換行、`commenters=""` | 換行與控制運算子是指令分界；關掉註解處理，避免 `x#y --no-verify` 的 `#` 把後面吃掉（寧可多擋） |
| D3 | heredoc | 切 token 前移除 heredoc 本文（`<<WORD` / `<<-WORD` / 引號 WORD，到 WORD 行為止）；逐字元追蹤引號，只認引號外的 `<<`；`<<<` 不算 | commit 訊息常用 heredoc，本文的 `don't` 會讓 shlex 失敗，本文的 `git commit` 字樣會誤觸發 |
| D4 | 續行 | 先移除 `\` + 換行 | 與 shell 相同；否則 `git \⏎commit` 會被當成兩個指令 |
| D5 | 辨識 git | 單一指令中任何位置 basename（去掉 `.exe`、不分大小寫）是 `git` 的 token 都當成 git 呼叫起點；`sh`/`bash`/`zsh`/`dash`/`ksh` 帶 `-c`（含 `-lc` 等合寫）時遞迴解析其字串，`eval` 遞迴解析其餘參數，最多 5 層 | 第 4 輪 review：只認指令開頭會漏掉 `timeout`、`xargs`、`bash -c`、`eval`；列舉前綴永遠不完整。代價是未加引號的 `echo git commit -n` 會多擋 |
| D6 | git 全域選項 | `-c`、`-C`、`--git-dir`、`--work-tree`、`--namespace`、`--config-env` 吃下一個 token（`--opt=v` 不吃）；其他 `-x` / `--xxx` 視為旗標；第一個非選項 token 是子命令 | 與 git 的 `handle_options` 一致 |
| D7 | 切換 repo | `-C`、`--git-dir`、`--work-tree`（含 `=` 形式）標記 `switches_repo` | 分支檢查只看 hook 的 `cwd`，這些寫法維持已知限制；`--no-verify` / `-n` 與 gate 照常判斷 |
| D8 | `commit -n` | 依序走訪參數，略過 `-m`、`-F`、`-c`、`-C`、`-t` 與長選項（`--message` 等）的值；短選項組合中 `n` 出現在吃值的字母之前即擋；`--` 之後不看 | 修好原本的已知限制 `git commit -m x -n`；`-mn`（訊息為 n）、`-m "fix -n"` 不誤擋 |
| D9 | `--no-verify` | commit 用 D8 的走訪；push 看 `--` 之前的參數；長選項縮寫（`--no-verif`，至少到 `--no-ver`）也算 | git 接受不含糊的長選項縮寫 |
| D12 | 參數字串 | **列舉安全的一方**：`DATA_COMMANDS`（`echo`、`printf`、`grep`、`rg`、`cat`、`gh`、`git` 等）的參數不解析；其他指令的參數字串含 `git` 字樣就遞迴解析；含 `$(...)`、反引號一律遞迴解析；命令中有 `sh`/`bash`/`eval`/`xargs`/`source` 時取消例外。取代原本解析 shell `-c` 選項的做法 | 第 4、5 輪 review 都在列舉「會執行字串的寫法」（前綴、`-O`、`--rcfile`、`-eo`），永遠列不完，漏列就是繞過；反過來列舉安全的一方，漏列只會多擋 |
| D13 | 防護範圍 | 只判斷命令文字裡寫明的 git 呼叫；執行時才決定的內容（變數展開、`.gitconfig`、`GIT_CONFIG_*`、script 檔）不在範圍，由 branch protection 與 CI 把關 | 沒有明確界線時，review 每輪都能找到新的 shell 技巧；heuristic hook 無法、也不該追求完整 |
| D14 | `-c` 覆寫 | `-c core.hooksPath=...` / `--config-env` 搭配 commit / push 視為跳過 hooks；`-c alias.x=...` 展開，`!` shell alias 遞迴解析 | 寫在命令文字裡、效果等同 `--no-verify` |
| D11 | redirect | 切 token 前移除 `N>&M`、`>&-`、`N<&M`，`&>` / `&>>` 改成 `>` / `>>` | 第 4 輪 review：`&` 是分界字元，`2>&1` 會把後面的 `--no-verify` 切到另一個指令 |
| D10 | 解析失敗 | 引號未配對等 `ValueError`：命令含 `git` 字樣 → block hook 直接阻擋（exit 2），請 Claude 改寫；不含 → 照舊跑其他 regex 規則。gate 則照常執行檢查 | hook 出錯一律 fail-closed；heredoc 已先移除，這種情況應很少 |

## 驗收條件

| # | 條件 | 驗證 | 狀態 |
|---|---|---|---|
| AC1 | 既有 block / allow / 分支檢查測試清單全部照樣通過 | 自動：`tests/hooks/test_block_dangerous_bash.py` | [x] |
| AC2 | `git commit -m x -n` 被擋，從 `KNOWN_GAPS` 移除 | 自動：同上 | [x] |
| AC3 | `-mn`、`-m "fix -n flag"`、`-- -n`（pathspec）不擋 | 自動：同上 | [x] |
| AC4 | `sudo` / `VAR=1` / `timeout` / `xargs` / `bash -c` / `eval` / `$(...)` / 反引號 / 續行 / heredoc 之後的 git 指令都能判斷；引號內的 `<<X` 不會藏住後面的指令；`2>&1`、`&>` 不會切開參數 | 自動：同上與 `tests/hooks/test_git_tokenize.py` | [x] |
| AC5 | heredoc 本文含 `don't`、`git commit --no-verify` 字樣 → 不誤擋、不解析失敗 | 自動：同上 | [x] |
| AC6 | `echo "git commit --no-verify"`、`git commit -m "skip --no-verify"` 不擋 | 自動：同上 | [x] |
| AC7 | 引號未配對且含 git → exit 2，訊息說明無法解析；不含 git → 照舊 | 自動：同上 | [x] |
| AC8 | `--no-verif` 縮寫被擋 | 自動：同上 | [x] |
| AC9 | `-C`、`--git-dir`、`--work-tree` 的 commit 在 main 的 cwd 放行（已知限制） | 自動：同上 | [x] |
| AC15 | `bash -O x -c`、`ssh`、`su -c`、`python -c`、雙引號內 `$(...)`／反引號、`echo ... \| bash`、`-c core.hooksPath`、`-c alias` 都會被判斷；`grep`／`echo`／`gh` 參數裡的 git 文字不誤擋 | 自動：`tests/hooks/` | [x] |
| AC10 | gate：`echo "git commit"`、heredoc 本文的 `git commit` 不觸發；`git -P commit`、`/usr/bin/git commit` 觸發；解析失敗時照常檢查 | 自動：`tests/test_pre_commit_gate.py` | [x] |
| AC11 | hooks README 的比對說明與已知限制更新；`permission-policy.md` 列出 main/master 上禁止 commit | 文件 | [x] |
| AC12 | `uv run python scripts/verify.py verify` → exit 0 | 自動 | [x] |
| AC13 | 真實 session：生成專案在 main 上請 Claude commit 被擋，訊息要求開分支 | 手動：M27 | [ ] |
| AC14 | 真實 session：本 repo 的 gate 在 verify 失敗時攔下內建 `/ship` 的 commit | 手動：M28 | [ ] |

## 已知限制

- 範圍外（D13）：變數展開（`$GIT commit`）、`.gitconfig` 的 alias 與 `core.hooksPath`、`GIT_CONFIG_*`、script 檔內的命令
- 多擋：未加引號的 `echo git commit -n`；非 `DATA_COMMANDS` 指令的參數含 git 指令文字；`-c core.hooksPath=<自訂路徑>`
- 分支檢查只看 hook 的 `cwd`：`cd` 到其他 repo、`-C`、`--git-dir`、`--work-tree` 不檢查
- 被引號包住的 `&&`、`;` 會被當成分界（只會多擋，不會漏擋）
- 關掉註解處理：`git commit -m x # --no-verify` 會被擋（多擋）
