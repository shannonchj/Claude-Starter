# Hooks

由 claude-starter 產生。Hook 是**確定性的防護層**，不是安全邊界：它們降低常見失誤的機率，但無法阻止刻意繞過。
完整的安全控制分層見 `docs/security/security-model.md`。

## Contract

依 Claude Code hooks 協定（code.claude.com/docs/en/hooks）：

| Exit code | PreToolUse | PostToolUse |
|---|---|---|
| 0 | 放行，進入一般 permission 流程 | 成功 |
| 2 | **阻擋**，stderr 回饋給 Claude | 無法撤銷（工具已執行），stderr 顯示給 Claude |
| 其他非 0 | **放行**，使用者看到 hook error | 放行 |

因為「其他非 0」等同放行，安全用途的 hook 必須用 exit 2 阻擋，不可依賴例外造成的 exit 1。

## 啟動器：run_hook.sh

**需求：`sh`。** Windows 需要安裝 Git for Windows（Claude Code 在 Windows 上本來就需要 Git Bash）。找不到 `sh` 時 hook 指令 exit 127，PreToolUse 會被當成放行，安全 hook 靜默失效；全域層的 `check_env.py`（`scripts/install_user.py` 安裝）會在 session 開始時偵測並警告，全域的 `guard_secrets.py` 不經過 `sh`，仍會保護機密檔。

所有 hook 都用 `sh "$CLAUDE_PROJECT_DIR"/.claude/hooks/run_hook.sh <guard|soft> <script.py>` 啟動，不直接寫 `python` 或 `python3`。`settings.json` 會 commit 並在不同作業系統間共用，寫死直譯器名稱時，只有 `python3` 的 macOS 會出現 `python: command not found`（反之亦然）。找不到指令的 exit 127 對 PreToolUse 等同放行，安全 hook 會因此靜默失效。

- 直譯器順序：環境變數 `CLAUDE_STARTER_PYTHON`（路徑不可含空白）→ macOS / Linux：`python3`、`python`；Windows（Git Bash）：`py -3`、`python`、`python3`。除了 macOS / Linux 的 `python3` 與 `CLAUDE_STARTER_PYTHON`，其他候選會先確認是 Python 3.9 以上，排除 Python 2 與 Microsoft Store 的假指令
- `guard`（安全 hook）：找不到可用的 Python，或腳本異常結束（exit 不是 0 或 2）時 **exit 2 阻擋**，stderr 說明原因與修正方式
- `soft`（格式化、通知等）：同樣情況 exit 0 放行，原因寫到 stderr
- `.claude/hooks/.gitattributes` 讓 `*.sh` 固定為 LF；Windows 的 `core.autocrlf` 轉成 CRLF 時 `sh` 無法執行

### 舊專案升級

用舊版 claude-starter 產生的專案，`.claude/settings.json` 的 hook 指令是 `python3 -X utf8 ...` 或 `python -X utf8 ...`。升級方式：

1. 從新版 starter 複製 `core/.claude/hooks/run_hook.sh` 與 `core/.claude/hooks/.gitattributes` 到專案的 `.claude/hooks/`
2. 在專案資料夾重新執行 `claude-starter`，它會替換 `.claude/settings.json` 中舊格式的 hook 指令；也可以手動修改（`settings.local.json` 只能手動修改），把 hook 指令改為：
   - PreToolUse 的安全 hook：`sh \"$CLAUDE_PROJECT_DIR\"/.claude/hooks/run_hook.sh guard <script>.py`
   - 其他 hook：`sh \"$CLAUDE_PROJECT_DIR\"/.claude/hooks/run_hook.sh soft <script>.py`
3. 在 Claude Code 執行 `/hooks` 確認指令已更新，再請 Claude 執行 `git push --force` 確認會被擋下

只想先止血時，把 hook 指令的 `python ` 改成本機有的 `python3 `（或反過來）即可，但其他作業系統的成員仍會遇到同樣問題。

| Hook | 事件 / matcher | 讀取欄位 | 輸入無法解析時 | 理由 |
|---|---|---|---|---|
| `block_dangerous_bash.py` | PreToolUse / `Bash` | `tool_input.command` | exit 2（fail-closed） | 安全 guard |
| `protect_files.py` | PreToolUse / `Read\|Edit\|MultiEdit\|Write\|Grep` | `tool_input.file_path`、Grep 為 `tool_input.path` | exit 2（fail-closed） | 安全 guard |
| `ruff_format.py`（python-fastapi stack） | PostToolUse / `Edit\|MultiEdit\|Write` | `tool_input.file_path` | exit 0（不做事） | 格式化不是安全控制，不應卡住工作 |

fail-closed 的副作用：若 Claude Code 未來改變 hook 輸入格式，所有 Bash / 檔案操作都會被擋，stderr 會提示更新 claude-starter 或用 `/hooks` 暫時停用。

## block_dangerous_bash.py：heuristic guard，不是 sandbox

以 regex 比對命令字串，攔截：`git reset --hard`、`git clean -f`、`DROP DATABASE/SCHEMA/TABLE`、`TRUNCATE TABLE`、`chmod 777`、`curl|wget ... | sh`、`gh pr merge`（Claude 不合併 PR）。

以下判斷不用 regex，而是先用 `shlex` 切 token（`walk_argvs()`；git 呼叫由 `git_invocations()` 取得）：git commit、git push、丟棄變更、rm、`gh api` 合併 PR。

**設計原則：放行方向的判斷不依賴對其他程式行為的假設。**哪些程式會執行字串參數、哪些 git 選項會吃值、git 怎麼解析 alias、heredoc 本文會不會被執行，只要假設錯了就是繞過。所以這些情況一律往多擋的方向處理；需要列舉時只列舉確定安全的項目，漏列只會多擋。

- 切 token 前先移除續行（`\` + 換行）；`2>&1`、`>&2`、`&>` 等 redirect 先移除或改寫，避免 `&` 把指令切開
- **heredoc 與 here-string 的本文不移除**，和其他文字一樣解析：`<<EOF` 的本文會展開 `$(...)`，`<<'EOF'` 的本文也可能被 `bash` 等接收端執行
- shlex 無法解析時（例如本文裡的 `don't`）改用**備援切詞**：去掉所有引號與反斜線，再以空白與分界字元切詞，整段當成一個指令。這種切法只會比 shlex 看到更多 git 呼叫，不會更少
- 以 `;`、`&&`、`||`、`|`、`&`、`(`、`)`、反引號、換行切成單一指令
- 單一指令中**任何位置**檔名是 `git` 的 token（`/usr/bin/git`、`"git"`、黏在重導向後的 `<<<git` 也算）都當成 git 呼叫，所以 `sudo`、`timeout`、`xargs` 等前綴不必列舉
- **參數字串沒有例外清單**：任何指令的參數字串，只要去掉引號與反斜線後含 `git` 字樣，且含空白或分界字元，就遞迴解析，例如 `sh -c`、`ssh`、`git rebase -x`、`git submodule foreach`、`echo ... | fish`、`python -c`。唯一不解析的情況是字串裡沒有 `git`
- rm 與 gh 的參數字串只要含 `rm`、`gh` 或 `git` 字樣（`WATCH`）也一樣遞迴解析，例如 `bash -c 'rm -rf /'`
- 第一個非選項 token 是主要子命令；不推測哪些全域選項會吃值，之後任何位置的 `commit` / `push` 也各自檢查
- **在命令中以 `-c alias.*` 定義 alias 時阻擋**：不模擬 git 的 alias 解析（例如內建指令不能被 alias 覆蓋），因為無法確定實際執行的子命令
- **commit / push 帶有設定時只放行確定安全的項目**：`-c` / `--config-env` 只放行 `user.*`、`color.*`、`advice.*`、`i18n.*`、`commit.gpgsign`、`core.editor`、`core.pager`、`core.quotepath`；命令中任何位置的 `GIT_*=` 賦值只放行 `GIT_EDITOR`、`GIT_SEQUENCE_EDITOR`、`GIT_PAGER`、`GIT_TERMINAL_PROMPT`、`GIT_AUTHOR_*`、`GIT_COMMITTER_*`。其他設定（例如 `core.hooksPath`、`include.path`、`GIT_CONFIG_*`、`GIT_DIR`）一律阻擋
- **跳過 git hooks**：`git commit` / `git push` 帶 `--no-verify`（含 `--no-ver` 以上的縮寫）、`-c core.hooksPath=...`，或 `git commit` 的短選項含 `-n`（略過 `-m`、`-F` 等選項的值，所以 `-m "fix -n"`、`-mn` 不擋）
- **在 main / master 上 commit**：用 hook 輸入的 `cwd` 執行 `git rev-parse --symbolic-full-name HEAD`（有同名 tag 時也能正確判斷），在 `main` / `master` 上就阻擋，要求先開 `feat/`、`fix/`、`chore/` 分支。以下情況放行：不是 git repo、還沒有任何 commit（第一個 commit）、detached HEAD、hook 輸入沒有 `cwd`
- **push**：
  - 略過會吃值的選項（`--repo`、`-o`、`--push-option`、`--receive-pack`、`--exec`；`--opt=value` 不吃）。第一個非選項 token 是 remote，其餘是 refspec；`--` 之後都是 refspec
  - force：`-f`、短選項組合含 `f`（`-fu`）、`--force`、`--force-with-lease`、`--force-if-includes`（含 `--for` 以上的縮寫），或任何 refspec 以 `+` 開頭
  - 目的分支：有 `:` 時取最後一個 `:` 之後，沒有就是整個 refspec；去掉 `refs/heads/` 或 `heads/` 後不分大小寫比對 `main` / `master`（涵蓋 `HEAD:main`、`:main` 刪除、`--delete main`）
  - `--all`、`--mirror`、matching refspec（`:`、`+:`）、目的地含 `*` 一律阻擋
  - 沒有寫 refspec，或 refspec 是 `HEAD` / `@`：目的地取決於目前分支。有 `-C`、`--git-dir`、`--work-tree` 時阻擋，要求明確寫出 `origin <分支>`；否則用 hook 的 `cwd` 判斷目前分支，在 main / master 上就阻擋
- **丟棄變更**：`git checkout` 或 `git restore` 的參數含整個目錄的 pathspec（`.`、`./`、`..`、`../`、`:/`、`*`、`./*`）時阻擋。`git restore` 只有在帶 `--staged` / `-S`、而且沒有 `--worktree` / `-W`（含縮寫）時放行；`git stash clear` 阻擋
- **rm**：任何位置檔名是 `rm` 的 token 都當成起點。不看遞迴旗標（不模擬選項縮寫；`rm *` 不加 `-r` 也會刪檔），目標去掉結尾 `/` 後屬於 `/`、`/*`、`~`、`~/*`、`$HOME`、`${HOME}`、`$HOME/*`、`${HOME}/*`、`.`、`./*`、`*`、`..`、`../*` 就阻擋；`--no-preserve-root`（含 `--n` 以上的縮寫）一律阻擋
- **gh**：`gh api` 的任何參數含 `/pulls/<數字>/merge` 時阻擋
- **巢狀超過 5 層**且命令含 `git` 字樣（去掉引號與反斜線後）時阻擋（fail-closed）；rm / gh 的解析遇到同樣情況且含 `git`、`rm`、`gh` 字樣時也阻擋

### 已知限制

以下繞過方式**目前不會被攔截**（變數展開的兩條在測試中以 strict xfail 固定，修好時測試會提醒更新本段）：

- `$GIT push origin main`、`rm -rf "$TARGET"`：變數展開，值在執行時才決定
- `cd ../other && git push`、沒有 `cwd` 或 `cwd` 不是 git repo 時的 `git push`：沒有 refspec 時只用 hook 的 `cwd` 判斷目前分支
- `push.default=matching`、`remote.<name>.push` 等設定造成的推送目的地：只看命令文字中的 refspec
- rm 的目標只比對上述清單：`rm -rf /usr`、`rm -rf ~/.config` 等其他重要路徑不擋；`find -delete`、`unlink`、其他語言的刪除操作也不擋
- `gh api graphql` 的 `mergePullRequest` mutation
- `cd ../other && git commit`、`git -C ../other commit`、`git --git-dir <path> commit`、`git --work-tree <path> commit`：分支檢查只看 hook 的 `cwd`，不看命令中切換的目錄或 repo（跳過 git hooks 的判斷仍涵蓋這些寫法）

**git commit 判斷的範圍**：只判斷命令文字裡寫明的內容，包括巢狀字串、命令替換、`-c` 設定與 `GIT_*=` 賦值。執行時才決定的內容不在範圍內：變數展開（`$GIT commit`、`git $FLAGS`）、跳脫序列組出的文字（`$'\x67it'`）、從檔案或網路讀進來的命令、`.gitconfig` 的 alias 與 `core.hooksPath`、session 中已存在的環境變數、script 檔內的命令。這些由 GitHub branch protection 與 CI 把關。

為了不漏擋，以下寫法會被多擋：任何字串提到 git 指令，例如 `echo "git commit -n"`、`git commit -m "docs: git commit -n"`；在 main 上 `grep "git commit"` 也會被當成 commit，請改用 Grep 工具。heredoc 本文也會被解析，所以 commit 訊息提到這些文字時，請用 Write 工具把訊息寫進檔案，再執行 `git commit -F <檔案>`（檔案內容在範圍外）。push / rm / gh / 丟棄變更也會多擋：`echo rm -rf /`、`git rm -r --cached .`（任何位置的 `rm` 都是起點）、commit 訊息提到 `rm -rf *` 或 `git push --force`、`echo "DROP TABLE"`、`git stash push -m clear`、`git restore -s HEAD~1 .`；在 main 上 `git log --grep push` 這類任何位置出現 `push` 的寫法。另外：`git log --grep commit -n 3` 這類任何位置出現 `commit` 的寫法、不在安全清單上的 `-c` 設定與 `GIT_*` 賦值、引號內的 `&&` 與 `;`（當成分界）、`#` 後的內容（不視為註解）、heredoc / here-string 本文裡的 git 指令文字，也都會被解析或阻擋。

regex 規則（reset --hard、clean -f、chmod 777、curl | sh、gh pr merge、SQL）未涵蓋：變數展開、alias、`eval`、script 檔內的命令、其他語言（`python -c`）執行的操作。
push 到 main 的繞過，真正的防線是 GitHub 端的 branch protection（見 `docs/security/permission-policy.md`「GitHub 端防護」）。
需要真正的隔離時，使用 Sandbox（`docs/security/sandbox-policy.md`）與 permission deny 規則，不要以增加 regex 代替。

## protect_files.py

- 阻擋讀寫：`.env`、`.env.*`（`.env.example` 除外）、`id_rsa`、`id_ed25519`、`credentials.json`、`*.pem`、`*.key`、`*.p12`、`*.pfx`、路徑中含 `secrets` 目錄或檔名
- 阻擋編輯（可讀）：常見 lockfile（`uv.lock`、`package-lock.json` 等）
- 比對不分大小寫，反斜線路徑會先正規化

限制：只檢查工具參數中的路徑。Bash 命令（如 `cat .env`）由 permission deny 規則處理；Grep 對整個目錄搜尋時，檔案層級的保護依賴 permission `Read(...)` deny 規則；script 自行開檔則兩者都無法涵蓋。

## ruff_format.py

- 只執行 `ruff format`（優先 `uv run ruff`）；`ruff check --fix` 會改變程式行為，不自動執行
- 只處理 `.py` / `.pyi`
- ruff 失敗或逾時（預設 30 秒，`CLAUDE_STARTER_RUFF_TIMEOUT` 可覆寫）→ exit 2，訊息顯示給 Claude
- 找不到 uv / ruff → exit 0，以 `hookSpecificOutput.additionalContext` 告知 Claude 未格式化
- 以子程序執行 ruff 不經過 Claude 的工具，不會再次觸發 hook

## 可選 hooks（預設不啟用）

`session_start.py` 與 `notify.py` **預設不複製**到專案（「複製到專案就要註冊，不註冊就不複製」）。需要時用產生器參數：

```bash
claude-starter --with-session-start          # 複製 session_start.py
claude-starter --with-notify                 # 複製 notify.py（Windows 不支援通知，見下表）
```

指定的腳本會複製到 `.claude/hooks/`，並註冊到個人的 `.claude/settings.local.json`（不進 git，已列在 `.gitignore`；各層 settings 的 hooks 會合併，不會取代專案的 hooks）。註冊內容來自 `.claude/settings.local.json.example`，也可以手動複製該檔使用。

Windows 使用者需要通知時，改用全域層（`~/.claude/settings.json`）的通知 hook，不要用 `notify.py`。

| Hook | 做什麼 | 不做什麼 |
|---|---|---|
| `session_start.py` | 輸出最多 3 行：git branch、未提交的檔案數、是否有 `docs/progress.md` | 不列檔名、不讀 progress 內容、不寫入任何檔案（git 使用 `--no-optional-locks`） |
| `notify.py` | macOS（osascript）/ Linux（notify-send）系統通知，文字依通知類型固定 | 通知不含任務內容（不轉送 message / title）；Windows 不支援通知，靜默略過 |

停用：從 `settings.local.json` 移除該段；暫時停用全部 hooks 可設 `"disableAllHooks": true`（Claude Code 無法只停用單一 hook 而保留設定）。

## 測試

在 claude-starter repo 中：`uv run pytest tests/hooks -v -rx`。測試只把 JSON 餵給 hook，不執行任何被測命令。
