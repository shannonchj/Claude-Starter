# Hook 的 push / rm 改用 tokenize

- 狀態：完成
- 日期：2026-12-13
- 分支：`feat/hook-tokenize-push-rm`
- 來源：`claude-starter-revision-plan.md` Phase G；[2026-12-12-hook-git-tokenize](2026-12-12-hook-git-tokenize.md)「非目標（第二階段）」的實作，沿用其設計原則 P0（放行方向的判斷不依賴對其他程式行為的假設）

## 背景與目標

`block_dangerous_bash.py` 的 push 與 rm 規則用 regex 比對整條字串。重現（2026-12-13，只把命令當 JSON 餵給 hook）：以下 17 條全部 exit 0（放行）

- `rm -rf ~/`、`rm -rf "$HOME"`、`rm -rf .`、`rm -rf *`、`rm -r -f /`、`rm -rf /*`、`rm --recursive --force /`、`bash -c 'rm -rf /'`
- `git push origin HEAD:main`、`git push origin +feat:main`、`git push origin +feat`、`git -C . push origin main`
- `psql -c "DROP TABLE users"`、`git checkout -- .`、`git restore .`、`git stash clear`、`gh api -X PUT repos/o/r/pulls/1/merge`

而 `git push origin feat && echo main` 被誤擋（exit 2）。重構前測試：`tests/hooks tests/test_pre_commit_gate.py` 497 passed、6 xfailed（`KNOWN_GAPS` 6 條）。

## 非目標

- 變數展開（`$GIT push origin main`、`rm -rf "$TARGET"`）、`.gitconfig` 的 `push.default` / `remote.<name>.push`
- `reset --hard`、`clean -f`、`chmod 777`、`curl | sh`、`gh pr merge`、SQL 仍用 regex
- 不新增依賴；hook 仍是單一檔案

## 驗收條件

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC1 | CP1 重構後測試結果與重構前完全相同 | 自動：重構前後 `pytest tests/hooks tests/test_pre_commit_gate.py -q -rx` 的 passed 數（497）與 xfail 清單（6 條）相同 | [x] |
| AC2 | G.5 的阻擋清單（加上補洞的寫法）→ exit 2 | 自動：`test_block_dangerous_bash.py::test_blocks_tokenized`、`test_blocks_push_without_refspec_on_main`、`test_tokenized_reasons` | [x] |
| AC3 | G.5 的放行清單 → exit 0；既有放行清單維持（`echo "DROP TABLE"` 除外，見偏離） | 自動：`test_allows_tokenized_rules`、`test_allows_push_without_refspec_on_feature_branch`、`test_allows_push_without_refspec_outside_git_repo`、`test_allows` | [x] |
| AC4 | `pre_commit_gate.py` 的測試全數通過，五個匯入名稱（`git_invocations`、`UnparsableCommand`、`GIT_WORD`、`QUOTING`、`may_commit`）不變 | 自動：`tests/test_pre_commit_gate.py` | [x] |
| AC5 | 原本 6 個 xfail 全部改為正常通過 | 自動：移到 `PUSH_BLOCKS` / `RM_BLOCKS` / `OTHER_BLOCKS` 後通過；`KNOWN_GAPS` 改放變數展開 2 條（strict xfail） | [x] |
| AC6 | verify exit 0 | 自動：`uv run python scripts/verify.py verify` | [x] |
| AC7 | 真實 session：請 Claude 執行 `git push --dry-run origin HEAD:main` → 被擋 | 手動：M38 | [ ] |

## 設計

依修訂計畫 G-D1～G-D12，以下是實作重點與偏離。

- G-D1：`argv_tree(command, watch_re)` 回傳每一層的 argv 與巢狀參數字串（以 (指令索引, token 索引) 對應），`walk_argvs()` 攤平成 list of list。`git_invocations()` 需要依層傳遞 `GIT_*=` 賦值、並維持呼叫順序（既有測試比對呼叫串列），所以改用 `argv_tree()` 走訪，而不是直接用攤平後的 `walk_argvs()`；對外名稱、簽章與行為不變。`should_recurse(token, watch_re=GIT_WORD)` 新增第二個參數，預設值維持原行為
- G-D3：`WATCH = \b(git|rm|gh)\b`；rm / gh 用 `walk_argvs(command, WATCH)`，git 沿用 `git_invocations()`
- G-D4～G-D7：`parse_push()`、`refspec_destination()`、`push_violation()`。訊息沿用既有文字；`-C` 等切換 repo 且沒有 refspec 時用新訊息，要求明確寫出 `origin <分支>`
- G-D8：`rm_violation()`；G-D9：`gh_merge_api()`；G-D10：`discards_changes()`；G-D11：移除 push、force push、rm 三條 regex，SQL 加上 `DROP TABLE`
- G-D12：rm / gh 的解析巢狀過深且命令含 `WATCH` 字樣時阻擋

### 與修訂計畫的差異（實作前經使用者同意）

1. push 補洞（計畫的 G-D6 會放行）：matching refspec `:` / `+:`、目的地含 `*` 一律擋（`PUSH_ALL_REASON`）；目的地除了 `refs/heads/` 也去掉 `heads/`，並不分大小寫比對；`@` 與 `HEAD` 同樣視為取決於目前分支。長選項依 git 的縮寫規則以前綴比對：`--for` 以上視為 force，`--al` / `--mi` 以上視為 `--all` / `--mirror`
2. rm 不看遞迴旗標：GNU rm 接受長選項縮寫（`--rec`、`--r`），列舉需要模擬 getopt；`rm *`、`rm /*` 不加 `-r` 也會刪檔。只要目標屬於危險清單就擋；`--no-preserve-root` 以前綴比對（`--n` 以上）
3. 丟棄變更擴充：`git restore` 只有帶 `--staged` / `-S` 而且沒有 `--worktree` / `-W`（含 `--wo` 以上縮寫）時放行（`--staged --worktree` 也會丟棄工作區）；`-s` 吃值，`-sS` 的 `S` 是值。checkout 與 restore 共用整個目錄的 pathspec 集合 `{., ./, .., ../, :/, *, ./*}`
4. `echo "DROP TABLE"`：既有放行清單中的這一條（template-hardening AC58 註明「以實際結果固定」）與 G-D11 衝突，regex 無法區分 echo 與 psql。移到阻擋清單，README 註明多擋；AC58 的舊規格不改
5. `KNOWN_GAPS` 原本 6 條全部修好，改放變數展開 `$GIT push origin main`、`rm -rf "$TARGET"`，xfail reason 改為「變數展開屬於範圍外」
6. 手動驗證編號：計畫暫定 M37，但 M30～M37 已由尚未合併的 Phase B～E 使用，本階段用 M38

### 已知限制與多擋（寫進 `core/.claude/hooks/README.md`）

- 沒有 refspec 時只用 hook 的 `cwd` 判斷目前分支：`cd ../other && git push`、沒有 `cwd`、`cwd` 不是 git repo 時放行（與 commit 檢查一致）
- `push.default=matching`、`remote.<name>.push` 等設定、rm 清單以外的重要路徑、`find -delete`、`gh api graphql` 的 merge mutation 不在範圍
- 多擋：`echo rm -rf /`、`git rm -r --cached .`、commit 訊息提到 `rm -rf *`、`echo "DROP TABLE"`、`git stash push -m clear`、`git restore -s HEAD~1 .`、main 上任何位置出現 `push` 的 git 指令（例如 `git log --grep push`）

## 實作計畫

### CP1. 抽出 `walk_argvs()`，行為不變
- [x] 狀態
- 修改內容：`core/.claude/hooks/block_dangerous_bash.py` 新增 `ArgvLevel`、`argv_tree()`、`walk_argvs()`，`git_invocations()` 改用 `argv_tree()`
- 驗證：`uv run pytest tests/hooks tests/test_pre_commit_gate.py -q -rx`
- 結果：497 passed、6 xfailed，xfail 清單與重構前相同
- 對應驗收條件：AC1、AC4

### CP2. push 規則
- [x] 狀態
- 修改內容：`parse_push()`、`refspec_destination()`、`push_violation()`；移除 push 相關的兩條 regex
- 驗證：`uv run pytest tests/hooks/test_block_dangerous_bash.py tests/hooks/test_git_tokenize.py -q -rx`
- 對應驗收條件：AC2、AC3、AC5

### CP3. rm、gh、丟棄變更、SQL
- [x] 狀態
- 修改內容：`rm_violation()`、`gh_merge_api()`、`discards_changes()`；移除 rm regex，SQL regex 加上 `DROP TABLE`
- 驗證：同 CP2
- 對應驗收條件：AC2、AC3、AC5

### CP4. 文件與整體驗收
- [x] 狀態
- 修改內容：`core/.claude/hooks/README.md`「block_dangerous_bash.py」與「已知限制」；`core/docs/security/permission-policy.md`；`docs/specs/2026-12-12-hook-git-tokenize.md`「非目標」；`REVIEW.md`「Do not report」；`docs/testing/manual-verification.md` M38
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：exit 0
- 對應驗收條件：AC6
