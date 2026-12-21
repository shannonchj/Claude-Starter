# Claude-Starter 部署流程改善實作指南

2026年12月21日 · @shannon

## 總覽

目標是讓部署與更新都變成「先看計畫、再套用、可回復」：任何寫入前都先列出會改什麼，使用者改過的檔案永遠不被覆蓋，所有變更都落在可丟棄的 git 分支或有備份的位置。全部改動在分支 `feat/safe-deploy` 上進行，每項一個 commit，commit 前跑 `uv run python scripts/verify.py verify`。

目前的問題：

- 專案的 Bash guard 只在全域層（專案層的 Bash hook 會讓 /steward 拒絕啟動）；沒裝全域層的電腦、雲端 session、Project threads 都沒有危險指令攔截，也沒有任何提示。
- 更新既有專案只有 `--force` 整個覆蓋或手動合併兩種選擇，產生器不刪廢棄檔，專案也沒記錄套用的模板版本。
- 全域層必須 clone repo 才能部署，因為 wheel 沒打包 `user/` 與 `install_user.py`。
- Workspace 結構不進 git，換電腦時 `--workspace` 部署不到任何東西。

| # | 項目 | 主要檔案 | 驗收方式 |
| --- | --- | --- | --- |
| 1 | 專案層補底防護 | `core/.claude/hooks/`、`core/.claude/settings.json`、`session_start.py` | 未裝全域層的專案仍會擋 `git push --force` |
| 2 | lock 檔 | `src/claude_starter/lockfile.py`、`cli.py` | 新專案出現 `.claude/claude-starter.lock.json` |
| 3 | `claude-starter update` | `src/claude_starter/update.py` | 改過的檔案不被覆蓋，更新落在新分支 |
| 4 | 單一入口 | `pyproject.toml`、`src/claude_starter/user.py` | 不 clone 也能 `claude-starter user install` |
| 5 | 遷移清單與 doctor | `migrations/`、`src/claude_starter/doctor.py` | `doctor` 正確顯示落後版本數 |

實作順序依風險排列：第 1 項是現存的防護缺口，第 2 項是安全更新的前提，所以先做這兩項。第 4 項只改變取得方式，風險最低，放在 update 之後。

## 1. 專案層補底防護（不註冊 Bash PreToolUse hook）

專案層只要註冊 Bash 的 PreToolUse hook，`/steward` 的 watch 就會拒絕啟動，`/ship-pr → /steward` 交付流程會中斷；這也是 719e4e0 把 `block_dangerous_bash.py` 移到全域層的原因。所以完整的 Bash 解析仍只放在全域層，專案層改用三種不是 Bash hook 的機制補底，並防止 Bash hook 被誤加回來。

| 防護 | 本機（有全域層） | 本機（無全域層） | 雲端 session | Project thread |
| --- | --- | --- | --- | --- |
| 全域 `block_dangerous_bash.py`（完整解析） | 有 | 無 | 無 | 無 |
| 專案 permission deny（1b） | 有 | 有 | 有 | 無 |
| SessionStart 缺席提示（1c） | 不需要 | 有 | 不提示 | 無 |
| CI、branch ruleset | 有 | 有 | 有 | 有 |

### 1a. 鎖住設計：專案層不得有 Bash PreToolUse hook

- 維持 `block_dangerous_bash.py` 只部署到全域層，也維持產生器「全域層已部署時移除專案舊註冊」的邏輯。
- 在 `test_template_structure.py` 加一條 contract：core 與每個 stack 的 settings、以及產生後的專案 settings，都不得有 matcher 含 `Bash` 的 PreToolUse hook。測試訊息寫明原因與 719e4e0，避免日後有人重新加回來。
- 在 `core/docs/security/security-model.md` 記錄這個限制，以及各執行環境的防護分佈（上表）。

### 1b. 專案層用 permission deny 補最關鍵的指令

permission 規則不是 hook，不會觸發 `/steward` 的檢查（需在 1e 實測確認）。它只比對指令文字，擋不住變體，但能在沒有全域層時擋下最常見的寫法。在 `core/.claude/settings.json` 的 `permissions.deny` 加入：

```json
"Bash(git push --force*)",
"Bash(git push -f*)",
"Bash(git push * --force*)",
"Bash(git push * -f*)",
"Bash(git push * main)",
"Bash(git push * master)",
"Bash(git push * HEAD:main*)",
"Bash(git push * HEAD:master*)",
"Bash(git * --hard*)",
"Bash(git clean *)",
"Bash(gh pr merge *)",
"Bash(gh api *merge*)",
"Bash(rm -rf /)",
"Bash(rm -rf / *)",
"Bash(rm -rf ~)",
"Bash(rm -rf ~/)",
"Bash(chmod 777 *)"
```

「在 main 上 commit」與 `--no-verify` 需要解析 git 狀態或參數組合，permission 規則做不到，仍只由全域 guard 與 branch ruleset 把關。

rm 規則刻意寫成完整指令：改用 `rm -rf /*` 或 `rm -rf ~*` 這類帶萬用字元的寫法，會連 `rm -rf /tmp/build`、`rm -rf ~/proj/.venv` 這種日常清理都擋下。

若「Claude-Starter 對齊最佳實踐實作指南」第 6 項已先合併，`--hard`、`git clean`、`gh pr merge`、`gh api *merge*` 四條已在 deny 中，只要補上其餘規則，避免重複。

### 1c. 偵測全域層缺席

全域 guard 現在是唯一的完整解析層，所以要讓「沒裝全域層」這件事很難被忽略：

1. 專案 `session_start.py` 改為預設註冊（SessionStart 不是 Bash PreToolUse）。找不到 `<claude_home>/claude-starter.json` 或其中沒有 guard 時，輸出一行警告；雲端（`CLAUDE_CODE_REMOTE=true`）不提示。維持永遠 exit 0、輸出不超過 3 行、不寫檔。
2. `claude-starter` 產生或 update 專案時，偵測不到全域層就印出警告，並提示 `claude-starter user install`。
3. 第 5 項 `doctor` 的「全域 Bash guard 未部署」改為 FAIL。

### 1d. 選用：沒有 /steward 的機器

新增 `--with-bash-guard`，沿用 `--with-*` 慣例：把 guard 複製到專案並註冊在 `.claude/settings.local.json`（不進 git），給不用 `/steward` 又無法安裝全域層的機器使用，例如共用的建置機。執行時印出「此專案的 /steward watch 將無法啟動」。1a 的 contract 只檢查進 git 的 settings，不受影響。

### 1e. 測試與驗收

- `test_template_structure.py`：1a 的 contract；deny 含 1b 的規則。
- `test_session_start.py`：全域層缺席時輸出警告、雲端不輸出、仍不寫檔。
- `tests/integration/test_cli.py`：`--with-bash-guard` 只寫進 `settings.local.json`。
- 手動驗證（寫進 `docs/testing/manual-verification.md`）：在產生的專案執行 `/ship-pr → /steward`，確認 watch 能啟動，以確定 permission deny 與 SessionStart hook 不會觸發 steward 的限制。
- 驗收：用空的 `CLAUDE_CONFIG_DIR` 開 session，請 Claude 執行 `git push --force origin <分支>`，應被專案 deny 擋下，並看到全域層缺席提示。

## 2. lock 檔：記錄模板版本與檔案 hash

產生器寫入檔案時，同時記下「寫入當下的內容 hash」。之後比對現在的 hash，就能分辨檔案是否被使用者改過，這是安全更新的前提。

### 2a. 格式

`.claude/claude-starter.lock.json`，進 git（團隊共用同一份基準）：

```json
{
  "schema": 1,
  "version": "0.3.0",
  "source": {
    "url": "https://github.com/shannonchj/Claude-Starter",
    "commit": "719e4e0…（完整 40 字元 SHA）",
    "dirty": false
  },
  "stack": "python-fastapi",
  "options": ["with-session-start"],
  "files": {
    "CLAUDE.md": { "sha256": "9f2c…", "origin": "template", "merge": "sections" },
    ".claude/skills/plan-feature/SKILL.md": { "sha256": "41ab…", "origin": "template" },
    ".claude/hooks/protect_files.py": { "sha256": "c07e…", "origin": "template" },
    "docs/architecture.md": { "origin": "preexisting" }
  }
}
```

| 欄位 | 意義 |
| --- | --- |
| `version` | 產生或最後一次 update 時的 claude-starter 版本（`__version__`） |
| `options` | 當時用的 `--with-*` 參數，update 時沿用 |
| `origin: template` | 由模板寫入，`sha256` 是寫入當下的內容 |
| `origin: preexisting` | 產生時檔案已存在而被略過，沒有 hash，之後永遠不碰 |
| `merge: sections` | CLAUDE.md 這類依 `##` 段落合併的檔案，另在 `sections` 記每段的 hash |

**`source` 是合併基準的來源，不依賴 tag。** 產生器執行時依下列順序取得自己的 commit：

1. 從 git 安裝時（`uv tool install git+https://…`、`uvx --from git+…`），讀安裝資訊裡的 `direct_url.json`（PEP 610）：`importlib.metadata.distribution("claude-starter").read_text("direct_url.json")` 的 `vcs_info.commit_id`。
2. 從 clone 執行時（`init.py`、`python3 -m claude_starter`），對套件所在目錄跑 `git rev-parse HEAD`；`git status --porcelain` 不為空就設 `dirty: true`。
3. 都取不到（例如從 PyPI 或已建置的 wheel 安裝）就寫 `commit: null`，並在產生時提示「之後 update 將沒有合併基準」。

`dirty: true` 或 `commit: null` 時，第 3 項會把基準視為不可信。

`settings.json` 與 `.gitignore` 不記 hash：它們本來就走「只增不減」的合併邏輯，lock 只記錄 claude-starter 加進去的規則與 hook 清單，供第 3 項判斷哪些可以移除。`settings.local.json`、`CLAUDE.local.md` 不列入。

### 2b. 計算規則

- hash 前先把 CRLF 正規化成 LF，避免 Windows `core.autocrlf` 讓所有檔案看起來都被改過。
- 只記 claude-starter 管理的檔案；使用者之後新增的檔案不在清單裡，自然不會被動到。
- 寫入順序：所有檔案寫完才寫 lock；中途失敗就不寫 lock，並沿用現有「不留半套狀態」的前置檢查。

### 2c. 實作位置

新增 `src/claude_starter/lockfile.py`：`load()`、`save()`、`hash_file()`、`classify(path)`。`cli.py` 在每次寫檔時呼叫記錄函式，最後統一 `save()`。重複執行（idempotent）時，lock 內容相同就不重寫，避免無意義的 diff。

### 2d. 沒有 lock 的舊專案：反推基準

舊專案沒有 lock，也沒有 tag 可以對應。第一次 update 時先建立 lock，基準依下列順序決定：

1. **使用者指定：** `--assume-ref <commit 或 tag>`，例如從專案的 git log 找到當初套用模板的日期，對應到 Claude-Starter 當天的 commit。
2. **自動反推：** `--assume-ref auto`。對每個直接複製的模板檔，在快取 clone 中用 `git log --format=%H -- core/<路徑>` 列出所有版本，逐一以 `git show <commit>:core/<路徑>` 比對：
   - 有完全相同的版本 → 那就是基準，檔案也確定未被修改。
   - 沒有 → 取差異行數最少的版本（`difflib`），標為「推測」。
   - 經過合併的 CLAUDE.md、REVIEW.md 不單獨推測，採用其他檔案最常對到的 commit。
3. **都無法決定：** 所有已存在的模板檔視為「已被修改」，只新增缺少的檔案。

推測結果（每個檔案對到哪個 commit、是完全相同還是推測）先印在計畫裡；`--apply` 前可用 `--assume-ref <commit>` 覆蓋。

### 2e. 測試

- `tests/unit/test_lockfile.py`：CRLF 與 LF 的 hash 相同、preexisting 不記 hash、寫入失敗時不產生 lock。
- `tests/integration/test_cli.py`：新專案有 lock 且每個模板檔都在清單中；重跑兩次 lock 不變；golden fixture 一併更新。

## 3. claude-starter update：計畫、套用、三方合併

`claude-starter update` 取代「重跑 + `--force`」。預設只印出計畫，加 `--apply` 才寫入，而且一律寫在新分支；使用者改過的檔案只做三方合併，合不了就另存，絕不覆蓋。

### 3a. 檔案分類

對每個檔案比對三件事：lock 記的 hash、磁碟上現在的 hash、新版模板的內容。

| 情況 | 判定 | 動作 |
| --- | --- | --- |
| 新版有，lock 沒有，磁碟沒有 | 新增 | 寫入 |
| 新版有，lock 沒有，磁碟已有 | 路徑衝突 | 不動，另存 `.starter-new` |
| 磁碟 = lock，模板有變 | 未修改 | 直接更新 |
| 磁碟 ≠ lock，模板沒變 | 使用者自訂 | 不動 |
| 磁碟 ≠ lock，模板有變 | 需合併 | 三方合併（3b） |
| lock 有，新版已移除，磁碟 = lock | 廢棄 | 刪除 |
| lock 有，新版已移除，磁碟 ≠ lock | 廢棄但已改 | 不動，列入報告 |
| `origin: preexisting`、`*.local*` | 不管理 | 永遠不動 |

改名依第 5 項的遷移清單處理：未修改就 `git mv`，已修改則保留舊檔並列入報告。

### 3b. 三方合併

- **基準版來源，依序嘗試：**
  1. lock 的 `source.commit`（`dirty` 為 false 且不是 null 時）。
  2. lock 的 `version` 對應的 tag `v<version>`（見 5b，從現在起每次發版都打）。
  3. 2d 反推或指定的 commit。
  4. 以上都沒有，合併類才另存 `.starter-new`。
- **產生基準版：** 在 `~/.cache/claude-starter/repo` 維護一份 `git clone --filter=blob:none` 的快取，缺少該 commit 時才 `git fetch`。用 `git worktree add --detach <暫存> <commit>` 取出舊版原始碼，在裡面用舊版自己的相容入口 `python3 init.py <stack> <空資料夾>` 加上 lock 記的 options，產生一份完整的舊版模板，用完就移除 worktree。這樣 CLAUDE.md、REVIEW.md 這類經過合併的檔案也有正確基準；快取存在後可以離線執行。只有存在「需合併」檔案時才建 worktree。
- **一般檔案：** `git merge-file -p <現在> <基準> <新版>`。乾淨合併就寫入；有衝突時保留原檔，把新版另存成 `<檔名>.starter-new`。不寫衝突標記進原檔，因為 CLAUDE.md、skill 裡的標記會直接被 Claude 讀進 context。
- **CLAUDE.md：** 沿用現有的 `##` 段落合併。每段比對 lock 的段落 hash，只更新使用者沒動過的段落；模板新增的段落插入對應位置；兩邊都改過的段落先試段落內三方合併，合不了才列入報告。
- **settings.json：** 維持只增不減的合併。claude-starter 以前加過、新版已拿掉的規則或 hook，只列在計畫裡，加 `--prune-settings` 才移除。

### 3c. 指令與流程

```
claude-starter update                 # 只印計畫，不寫入
claude-starter update --json          # 計畫輸出成 JSON（給 CI 或 Claude 讀）
claude-starter update --apply         # 在新分支套用
claude-starter update --apply --to v0.4.0
```

`--apply` 的步驟：

1. 前置檢查：必須在 git repo 內、`git status --porcelain` 為空、目標分支不存在；任一不符就停止，不寫任何檔案。
2. 從目前 HEAD 建立 `chore/claude-starter-v<新版>` 並切過去。
3. 依 3a 寫入、刪除、改名，最後更新 lock。
4. 如果有 `scripts/check.sh`，跑一次並印出結果（只報告，不影響結果）。
5. commit 成 `chore: update claude-starter templates to v<新版>`；`--no-commit` 可略過。
6. 印出摘要：各類檔案數量、所有 `.starter-new` 清單，以及回復方式 `git switch - && git branch -D <分支>`。

非 git 專案的 `--apply` 必須搭配 `--backup-dir <路徑>`，沿用 install\_user.py 的備份流程。

### 3d. 舊的 --force

`claude-starter --force` 改為必須同時加 `--yes`，內部等於 `update --apply --overwrite-modified`：一樣走前置檢查、新分支與 commit，被覆蓋的內容留在 git 歷史中可以找回。README「升級既有專案」的手動清單改為指向 update。

### 3e. 測試

新增 `tests/integration/test_update.py`，每種分類至少一個案例，全部在 tmp git repo 執行：

- 未修改檔被更新、自訂檔不變、可合併檔乾淨合併、衝突檔產生 `.starter-new` 且原檔不變。
- 廢棄且未改的檔案被刪除，已改的保留；`preexisting` 與 `*.local*` 完全不動。
- 工作目錄不乾淨、分支已存在時拒絕且不寫檔；預設模式不寫任何檔案。
- 基準來源：在 tmp 建一個假的 Claude-Starter repo（兩個 commit、沒有 tag），確認只靠 \`source.commit\` 就能三方合併；\`dirty\` 或 \`commit: null\` 時改走 tag，再退到另存；\`--assume-ref auto\` 能對到正確 commit。全部不連網路。

## 4. 單一入口：全域層不必 clone

把 `user/` 與部署邏輯打包進 wheel，讓專案層與全域層都用同一個 `claude-starter` 指令。換新電腦只要 `uv tool install` 一次。

### 4a. 打包

- `pyproject.toml` 的 force-include 加入 `user/`，但排除 `user/workspace/`（個人資料不進 wheel）。
- 把 `scripts/install_user.py` 的邏輯搬到 `src/claude_starter/user.py`。舊腳本保留成一行轉呼叫，讓 clone 後的用法繼續可用。
- 不帶子指令時維持現在的行為（產生專案），舊指令不會壞。

### 4b. 子指令

```
claude-starter user diff
claude-starter user install [--yes] [--claude-home <路徑>] [--python <路徑>] [--no-sandbox]
claude-starter user install --workspace-from <路徑或私有 git repo>
```

流程沿用現有的「diff → 確認 → 備份 → 寫入」，備份仍放在 `<claude_home>/backup-<時間>/`。

`{{PYTHON}}` 預設換成執行當下的 `sys.executable`（uv tool 的虛擬環境）。如果之後移除了 claude-starter，全域 hook 會找不到直譯器，所以：

- `claude-starter.json` 記下使用的 Python 路徑。
- 第 5 項的 `doctor` 會檢查該路徑是否還存在。
- 想不跟著工具移除的人，可用 `--python` 指定系統 Python。

### 4c. Workspace 來源

Workspace 結構是個人資料，繼續不進公開 repo。建議放在一個私有 repo（例如 `claude-workspace`），用 `--workspace-from` 指定：

- 來源是本機路徑就直接讀；是 git URL 就 clone 到暫存資料夾後讀。
- 只部署資料夾結構與各資料夾的 `CLAUDE.md`、`.claude/settings.json`，不搬內容檔案。
- 目標不存在 → 寫入；內容相同 → 略過；內容不同 → 不覆蓋，另存 `.starter-new`。永不刪除目標中的檔案。
- 舊的 `--workspace <路徑>` 保留為「部署目的地」，與 `--workspace-from` 搭配使用；只給目的地、沒有來源時，明確印出「未指定 workspace 來源，沒有部署任何檔案」，不再靜默略過。

### 4d. 測試

- `test_packaging.py`：wheel 含 `user/` 與 `claude_starter/user.py`，不含 `user/workspace/`。
- `tests/test_install_user.py` 改為測 `claude-starter user`；另加一個案例確認 `scripts/install_user.py` 轉呼叫仍可用。
- workspace：本機來源部署、內容不同時產生 `.starter-new`、只給目的地時印出提示。

## 5. 版本遷移清單與 claude-starter doctor

README 的手動升級清單改成機器可讀的遷移檔，讓 update 能安全地改名、刪除；再用 `doctor` 一次看出專案與電腦的狀態。

### 5a. 遷移檔

每次發版在 `src/claude_starter/migrations/` 加一個檔案，沒有變動也放空清單：

```json
{
  "version": "0.3.0",
  "renamed": [
    { "from": ".claude/skills/review/SKILL.md", "to": ".claude/skills/review-changes/SKILL.md" }
  ],
  "removed": [".claude/hooks/old_hook.py"],
  "settings_removed": {
    "hooks": ["old_hook.py"],
    "permissions": { "allow": [] }
  },
  "notes": "block_dangerous_bash.py 回到專案層"
}
```

update 依版本順序套用 lock 版本（不含）到目標版本之間的所有遷移檔，每筆都依第 3 項的分類處理：檔案未修改才改名或刪除。`notes` 印在計畫最上方。`CHANGELOG.md` 繼續給人讀，但不再是升級的唯一依據。

### 5b. 發版流程調整

1. 更新 `__version__`。
2. 新增對應的遷移檔。
3. 跑 verify。
4. 打 tag `v<版本>`，第 3 項取得基準版時靠這個 tag。

**立即補 tag：** 目前 repo 沒有任何 tag。在開始實作前，先對現在的 main 打 `v<目前 __version__>`。想讓舊專案更容易反推，可以再用 `git log --format='%h %ad' -- src/claude_starter/__init__.py` 找出每次改版號的 commit，補上對應的歷史 tag。有了 `source.commit` 之後，tag 只是備援，忘記打 tag 也不會讓 update 失去基準。

`test_packaging.py` 加一個檢查：目前的 `__version__` 必須有對應的遷移檔，且檔案中的路徑都不含 `..`。

### 5c. claude-starter doctor

在專案內執行，只讀不寫，逐項輸出 OK / WARN / FAIL；任一 FAIL 就 exit 1，可用在 CI。

| 檢查 | WARN / FAIL 條件 |
| --- | --- |
| 模板版本 | lock 版本落後已安裝的工具版本（WARN，印出落後幾版與各版 notes） |
| 最新版 | 加 `--online` 時用 `git ls-remote --tags` 查最新 tag；預設不連網路 |
| lock 檔 | 不存在（WARN，提示 update 的 `--assume-version`） |
| 全域層 | 未部署或有漂移（WARN） |
| 全域 hook 的 Python | `claude-starter.json` 記的路徑不存在（FAIL） |
| Bash guard | 全域層未部署 guard，或專案進 git 的 settings 仍註冊 `block_dangerous_bash.py`（FAIL） |
| `sh` | 找不到（Windows 未裝 Git for Windows，FAIL） |
| 沙箱依賴 | Linux / WSL2 缺 `bwrap` 或 `socat`（WARN） |
| 待處理檔案 | 還有 `.starter-new` 沒處理（WARN，列出清單） |

實作放在 `src/claude_starter/doctor.py`，每項檢查是一個回傳 `(狀態, 訊息)` 的函式，方便個別測試。

### 5d. 測試

- `tests/unit/test_migrations.py`：多版本依序套用、已修改檔案不改名不刪除。
- `tests/unit/test_doctor.py`：每項檢查至少一個 OK 與一個非 OK 案例；缺 `sh` 時 exit 1；預設不連網路。

## 使用者部署流程（改善後）

改完之後，README 的部署說明可以縮成下面四種情境。每個會寫入的步驟都有「先看計畫」的對應指令。

**換新電腦**

```
uv tool install git+https://github.com/shannonchj/Claude-Starter@v0.3.0
claude-starter user diff
claude-starter user install --workspace <目的地> --workspace-from <私有 repo>
claude-starter doctor
```

Windows 要先裝 Git for Windows；`doctor` 會檢查。

**建立新專案**

```
cd my-project
claude-starter --stack python-fastapi
```

新專案會帶有 lock 檔與專案層 permission deny 補底（不含 Bash hook，/steward 可正常使用）。

**更新既有專案**

```
uv tool upgrade claude-starter
cd my-project
claude-starter doctor
claude-starter update            # 看計畫
claude-starter update --apply    # 在 chore/claude-starter-v<版本> 分支套用
```

接著處理報告列出的 `.starter-new`，用 `git diff main...` 檢查後開 PR。不想要這次更新，就執行 `git switch - && git branch -D <分支>`。

**沒有 uv 的環境**

clone repo 後執行 `python3 -m claude_starter ...`（取代 `init.py`）。`init.py` 保留一個版本，印出棄用提示，下一個主版本移除。

更新完成後，README「升級既有專案」的手動清單改成一句「執行 `claude-starter update`」，舊版專案的首次升級則說明 `--assume-version` 的用法。

## 在 terminal 執行

1. 在這份文件的匯出選單選 Markdown，存成 `docs/specs/2026-12-21-safe-deploy.md`。
2. 在 repo 根目錄執行 `git switch -c feat/safe-deploy`。
3. 啟動 `claude`，按 Shift+Tab 切到 Plan mode，貼上下面的 prompt。

```
請依 docs/specs/2026-12-21-safe-deploy.md 實作第 1 到 5 項，並更新 README 的部署與升級說明。

規則：
- 先列出每一項要改的檔案、新增的模組與測試，等我確認再動手。
- 依文件順序做，一項一個 commit（英文 Conventional Commits），commit 前跑 uv run python scripts/verify.py verify。
- 維持現有慣例：Python 3.8+ 標準函式庫、無第三方依賴、Windows 與 macOS/Linux 都要能跑；hook 經 run_hook.sh 啟動並註冊。
- 舊指令要相容：不帶子指令的 claude-starter、scripts/install_user.py、init.py 都要繼續可用（init.py 只多一行棄用提示）；python3 -m claude_starter 需要 __main__.py。
- 所有寫入使用者檔案的路徑都要先有 dry-run 輸出與對應測試；測試只在 tmp 目錄與 tmp git repo 執行，不連網路。
- 遇到文件沒寫清楚或與現有程式衝突時停下來問我，例如 /steward 是否也會因 SessionStart hook 或 permission deny 拒絕啟動、舊版 commit 的 init.py 入口是否都能產生模板、lock 檔在 CLAUDE.md 段落 hash 的格式。
- 每項做完回報：改了哪些檔案、verify 輸出的最後 20 行、該項的驗收步驟我要怎麼手動跑。
```

4. 全部完成後更新 `__version__`、新增第一個遷移檔、在 `CHANGELOG.md` 記錄，用 `/ship-pr` 開 PR；合併後打 tag。

## 最終驗收清單

用兩個暫存資料夾測試：一個用新版產生，另一個先用上一個 tag 產生再更新。

- [ ] 用空的 `CLAUDE_CONFIG_DIR` 開 session，`git push --force` 被專案 permission deny 擋下，並看到全域層缺席提示；在產生的專案跑 /ship-pr → /steward，watch 正常啟動
- [ ] 新專案有 `.claude/claude-starter.lock.json`，重跑兩次 lock 不變
- [ ] 舊專案改過 CLAUDE.md 一個段落後跑 `update`：計畫正確分類，預設模式不寫入任何檔案
- [ ] `update --apply`：工作目錄不乾淨時拒絕；乾淨時在新分支套用並 commit，改過的段落保留
- [ ] 在 repo 沒有 tag 的情況下，只靠 lock 的 source.commit 也能三方合併；衝突檔產生 `.starter-new`，原檔不變；廢棄且未修改的檔案被刪除
- [ ] `git switch - && git branch -D <分支>` 後專案完全回到更新前
- [ ] 不 clone，只用 `uv tool install` 就能 `claude-starter user install`
- [ ] 只給 `--workspace` 沒給來源時，印出明確提示
- [ ] `claude-starter doctor` 正確顯示落後版本數；拿掉 `sh` 時回報 FAIL 並 exit 1
- [ ] Windows（Git Bash）與 macOS/Linux 的 CI 矩陣都通過

## 來源

- [Claude-Starter 規則與機制總覽](https://claude.ai/artifact/2nq2AGBPnGg8r7mQiGZQfr)
- [Claude-Starter 對齊最佳實踐實作指南](https://claude.ai/artifact/HA9YdeLqrCnbREiUf2cCEL)
- 部署方式現況說明（使用者提供）
