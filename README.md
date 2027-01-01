# claude-starter

Claude Code 協作開發的基礎模板。分成「通用核心（core）」與「技術棧（stacks）」兩層，
用 `claude-starter` 指令組合後複製到任何專案。

## 目錄結構

```text
claude-starter/
├── README.md
├── pyproject.toml                # 打包設定：註冊 claude-starter 指令，core/、stacks/ 打包為模板
├── init.py                       # 舊用法相容入口（不需安裝）
├── src/claude_starter/cli.py     # 指令本體：core + 指定 stack → 目標專案
├── src/claude_starter/lockfile.py  # 專案的 .claude/claude-starter.lock.json：模板版本、來源 commit、檔案 hash
├── src/claude_starter/update.py    # claude-starter update：依 lock 分類檔案，計畫 → 在新分支套用
├── src/claude_starter/base.py      # update 的合併基準：快取 clone + worktree 產生舊版模板
├── core/                         # 通用，所有專案共用
│   ├── CLAUDE.base.md            # CLAUDE.md 骨架（stack 同名段落取代佔位，其餘插入 @@STACK@@）
│   ├── CLAUDE.local.md.example   # 個人專案規則範例（不進 git）
│   ├── REVIEW.md                 # PR review 規則（GitHub workflow 正式審查與本地選用的 /code-review 共用，含 review-scope）
│   ├── .gitignore                # 通用忽略規則（與目標專案既有 .gitignore 合併）
│   ├── .mcp.json                 # MCP 伺服器設定（預設空）
│   ├── .github/
│   │   ├── workflows/claude-code-review.yml  # PR 自動 review：plan → 分片 review → summary
│   │   └── scripts/
│   │       ├── review_plan.py            # 依 review-scope 決定要審的檔案、切分片、增量輪次
│   │       └── review_summary.py         # 彙整結果、留 inline comment、覆蓋率閘門
│   ├── .claude/
│   │   ├── settings.json         # 通用權限 + 安全 hooks + skillOverrides（關掉內建 /ship、/code-review 只能自己輸入）
│   │   ├── settings.local.json.example  # 個人設定範例（選用 hooks 的註冊方式）
│   │   ├── hooks/
│   │   │   ├── run_hook.sh               # 跨平台 Python 啟動器（guard fail-closed / soft 放行）
│   │   │   ├── protect_files.py          # 擋讀寫機密檔（模式與全域 guard_secrets.py 一致）、擋手改 lockfile
│   │   │   ├── session_start.py          # SessionStart：branch、progress、全域 guard 缺席警告
│   │   │   └── notify.py                 # 選用：--with-notify 才複製（不支援 Windows）
│   │   ├── skills/
│   │   │   ├── plan-feature/SKILL.md     # /plan-feature 需求 → 可驗證 AC → checkpoints
│   │   │   ├── ship-pr/SKILL.md          # /ship-pr 交付到開 PR：範圍、機密內容、Quality Gate → commit → push → 開 PR
│   │   │   ├── steward/SKILL.md          # 內建 /steward watch（與 PR Steward）讀的 repo 規則，不是指令
│   │   │   ├── progress/SKILL.md         # /progress 更新進度檔（跨 session 記憶）
│   │   │   └── verify-app/SKILL.md       # /verify-app 實際啟動應用、走一次真實流程並貼出輸出（避開內建 /verify）
│   │   └── agents/
│   │       ├── architect.md              # 唯讀架構調查與方案比較（條件式）
│   │       ├── code-reviewer.md          # 唯讀審查（使用者指名時才委派）
│   │       ├── researcher.md             # 唯讀搜尋，只回報結論
│   │       ├── security-reviewer.md      # 唯讀安全審查（使用者指名時才委派）
│   │       ├── test-writer.md            # 撰寫測試
│   │       └── verifier.md               # 唯讀執行 Quality Gate，回報 PASS/FAIL/BLOCKED/NOT RUN
│   └── docs/
│       ├── README.md                     # 文件放置規則與導覽
│       ├── progress.md                   # 進度（/progress 維護，40 行內）
│       ├── progress-archive.md           # 進度存檔（平常不讀）
│       ├── architecture/overview.md
│       ├── guides/ai-coding-guidelines.md  # AI 開發規範、文件同步對照、回報格式
│       ├── specs/_template.md
│       └── decisions/0000-template.md
├── stacks/
│   ├── _template/                # 新增技術棧時複製這個資料夾
│   │   ├── CLAUDE.stack.md
│   │   ├── settings.stack.json
│   │   ├── review-scope.txt      # 注入 REVIEW.md 的 review-scope
│   │   ├── codeowners.txt        # 接在 .github/CODEOWNERS 之後的技術棧專屬路徑
│   │   ├── gitignore             # 技術棧專屬忽略規則
│   │   ├── scripts/check.sh      # Quality Gate 唯一入口 → 專案根目錄 scripts/（佔位：回報 BLOCKED）
│   │   ├── github/workflows/ci.yml  # → .github/workflows/ci.yml，每個 PR 跑 check.sh
│   │   ├── docs/                 # → 專案 docs/（python-fastapi：guides/cloud-environment.md 雲端環境設定）
│   │   └── hooks/
│   └── python-fastapi/           # Python 3.12 + FastAPI + PostgreSQL
│       ├── CLAUDE.stack.md
│       ├── settings.stack.json
│       ├── review-scope.txt
│       ├── gitignore
│       ├── hooks/ruff_format.py
│       ├── rules/                # 路徑範圍規則 → .claude/rules/（api、database、testing）
│       └── agents/migration-reviewer.md  # 唯讀 Alembic migration 審查
├── user/                         # 全域層的唯一來源，用 claude-starter user install 部署（打包進 wheel，workspace/ 除外）
│   ├── CLAUDE.md                 # 個人全域偏好 → ~/.claude/CLAUDE.md
│   ├── settings.json             # 全域機密 deny、autoMode 規則 + guard hook（合併進 ~/.claude/settings.json）
│   ├── settings.sandbox.json     # OS 沙箱設定（只在 macOS / Linux 合併；--no-sandbox 略過）
│   ├── hooks/
│   │   ├── guard_secrets.py      # 全域機密保護（檔案工具與 Bash / PowerShell 指令），不依賴 sh
│   │   ├── block_dangerous_bash.py  # 全域危險指令 guard：rm -rf、push main、force push、main 上 commit…（放全域才不會擋 /steward）
│   │   └── check_env.py          # SessionStart：找不到 sh、沙箱缺 bwrap / socat、SSH remote 時警告
│   └── workspace/                # Workspace 資料夾層（Work、Sandbox、Notes、Data），--workspace 時部署；不進 git，只留在本機
├── scripts/
│   ├── verify.py                 # Quality Gate 唯一入口
│   └── install_user.py           # 舊用法相容入口：轉呼叫 claude_starter.user（diff / install）
├── CLAUDE.md、.claude/settings.json  # 本 repo 自身的規則（meta 層）
```

### 分層

| 層 | 位置 | 放什麼 |
|---|---|---|
| 全域 | `user/` → `~/.claude/` | 個人偏好（語言、溝通、工作習慣）、全域機密 deny、`guard_secrets.py` 與 `block_dangerous_bash.py` |
| Workspace 資料夾 | `user/workspace/` → `<Workspace>/…` | 資料夾性質的約束（Work 不外流、Sandbox 放寬、Notes 不改原文、Data 原始資料唯讀） |
| 專案共用 | `core/` | 專案核心規則、Git 規範、Quality Gate 格式、安全 hooks、skills、agents |
| 技術棧 | `stacks/<stack>/` | 環境指令、框架規則、路徑範圍 rules、stack agent、格式化 hook |
| 單一專案 | 產生後的 `CLAUDE.md` 佔位、`docs/`；`CLAUDE.local.md`、`.claude/settings.local.json`（不進 git） | 專案描述、架構、規格、本機差異 |

規則文字只放在一個擁有者，其他位置寫「見 X」；settings 的 deny / ask 與 hook 是強制層，可以多層重複。

## 快速開始

需求：[uv](https://docs.astral.sh/uv/)、Python 3.8+（指令與 hooks 都用 Python 撰寫，無第三方套件）；GitHub Actions 上的 review 腳本使用 Python 3.10。

### 安裝成指令（建議）

```bash
# 安裝一次（只寫入使用者目錄：uv 的 tools 資料夾與 ~/.local/bin，不影響系統 Python）
uv tool install git+https://github.com/shannonchj/Claude-Starter

# 在專案資料夾中執行
cd my-project
claude-starter                          # 預設技術棧 python-fastapi，已存在的檔案不會被覆蓋
claude-starter --stack <stack>          # 指定技術棧
claude-starter --list                   # 列出可用技術棧
claude-starter --force                  # 強制覆蓋既有檔案（.claude/settings.json 一律合併，不會覆蓋）
claude-starter --target ../other        # 套用到其他資料夾

# 模板更新後
uv tool upgrade claude-starter

# 移除
uv tool uninstall claude-starter
```

要固定版本時，在網址後加 tag 或分支：`git+https://github.com/shannonchj/Claude-Starter@v0.1.0`。

### 不安裝、一次性執行

```bash
cd my-project
uvx --from git+https://github.com/shannonchj/Claude-Starter claude-starter --stack python-fastapi
```

### 舊用法（clone 本 repo 後執行，不需 uv）

```bash
python3 init.py --list
python3 init.py ../my-project                # 預設技術棧
python3 init.py <stack> ../my-project [--force]
```

### 選用 hooks

`notify.py` 預設不複製，需要時加 `--with-notify`：複製腳本並註冊到 `.claude/settings.local.json`（不進 git）。`notify.py` 不支援 Windows，Windows 請改用全域層的通知 hook。

`--with-bash-guard`：把危險指令 guard 註冊到 `settings.local.json`，給不用 `/steward`、又無法部署全域層的機器；此專案的 `/steward` watch 將無法啟動。`session_start.py` 已預設註冊，`--with-session-start` 不再需要。各執行環境的危險指令防護見 `core/docs/security/security-model.md`「危險指令防護的分佈」。

### 全域設定與 Workspace

```bash
claude-starter user diff                                    # 比對 user/ 與 ~/.claude
claude-starter user install                                 # 逐一確認後寫入，先備份
claude-starter user install --workspace <目的地> --workspace-from <本機資料夾或私有 git repo>
```

`user/` 打包在 `claude-starter` 裡，換新電腦只要 `uv tool install` 一次，不必 clone。clone 後的舊用法 `py -3 scripts/install_user.py diff|install` 仍可用。

hook 指令會寫入 Python 的絕對路徑（不經過 sh，Windows 原生可用）：預設為執行指令的直譯器，在 venv（包含 uv tool 的環境）中改用它的 base 直譯器，移除 claude-starter 後 hook 仍可執行；要指定時加 `--python`。

**Workspace**：個人資料夾結構不進公開 repo。來源依序為 `--workspace-from`（本機資料夾，或 git URL 會先 clone 到暫存資料夾）→ 從 clone 執行時 repo 的 `user/workspace/`（印出「使用 <路徑> 作為 workspace 來源」；依套件檔案位置判斷，不看目前所在的資料夾，所以 `uv tool install` 的版本不會使用）→ 都沒有就印出「未指定 workspace 來源，沒有部署任何檔案」。只部署資料夾結構與各資料夾的 `CLAUDE.md`、`.claude/settings.json`，不搬內容檔案，也不刪除目的地的檔案。

**寫入規則**：內容不同的既有檔案先顯示 diff、逐一詢問，同意後備份到 `~/.claude/backup-<時間>/` 再覆蓋；`--yes` 不詢問（仍備份）。沒有終端機可以回答（例如由 Claude 或腳本執行）又沒加 `--yes` 時，不等待輸入：只建立缺少的檔案與資料夾，內容不同的既有檔案全部跳過並列出清單。

`settings.json` 只合併 `permissions.deny`、`autoMode` 的四個清單（去重聯集，第一項固定為 `"$defaults"`）與 claude-starter 管理的 hooks，model、theme、statusLine、其他 hooks 保留。`autoMode` 只從使用者層讀取，部署後執行 `claude auto-mode critique` 檢查規則，`claude auto-mode defaults` 對照內建規則；自動化腳本用 `claude -p` 時加 `--permission-mode auto`。`verify.py` 會檢查已部署的檔案是否漂移。

**Windows 需求**：專案層的 hooks 透過 `sh` 啟動，需要 Git for Windows。

### 會做哪些事

1. 複製 `core/` 全部內容到目標專案
2. 組合 `CLAUDE.md`：`CLAUDE.stack.md` 中與 `CLAUDE.base.md` 同名的 `##` 段落（「環境與指令」「目錄」）取代 base 的佔位內容，其他段落（「技術棧規則」）插入 `@@STACK@@` 位置
3. 組合 `REVIEW.md`：用 `stacks/<stack>/review-scope.txt` 取代 `review-scope` 區塊（沒有就用 core 的通用預設）
4. 合併 `core/.claude/settings.json` 與 `stacks/<stack>/settings.stack.json`（權限清單去重、hooks 依事件合併），再合併進既有 `.claude/settings.json`（保留既有設定，舊格式的 hook 指令會被替換；既有檔案不是合法 JSON 時不寫入任何檔案並以 exit 1 結束）
5. 複製 stack 的 `hooks/`、`skills/`、`agents/`、`rules/`（若有）到 `.claude/`，`scripts/` 到專案根目錄（`*.sh` 設為可執行）、`github/` 到 `.github/`、`docs/` 到 `docs/`；`.github/CODEOWNERS` 由 core 版本接上 stack 的 `codeowners.txt`；`notify.py`、專案層的 `block_dangerous_bash.py` 只在指定 `--with-*` 時複製
6. 合併 `core/.gitignore` 與 `stacks/<stack>/gitignore`，只追加目標專案缺少的規則
7. hooks 指令一律透過 `.claude/hooks/run_hook.sh` 啟動，由它在執行時尋找 Python 3，產生的 `settings.json` 與平台無關（見 `core/.claude/hooks/README.md`「啟動器」）
8. 全部寫完後寫入 `.claude/claude-starter.lock.json`（進 git）：claude-starter 版本、來源 commit（從 git 安裝時讀安裝資訊，clone 執行時用 `git rev-parse`；模板有未 commit 的修改時標為 `dirty`）、stack、`--with-*` 參數，以及每個模板檔寫入當下的 sha256（CRLF 視同 LF；CLAUDE.md 另記每個 `##` 段落）。產生前已存在、內容與模板不同的檔案記為 `preexisting`，之後不碰；沒有 lock 的舊專案重跑時記為 `unknown`。`settings.json`、`.gitignore` 不記 hash，只在 `managed` 記模板加入的規則。重跑時內容相同就不重寫；中途失敗不寫 lock

## 初始化後的檢查清單

- [ ] 編輯 `CLAUDE.md`：替換所有 `<...>` 佔位內容，刪掉不適用的規則
- [ ] 在專案中啟動 Claude Code，執行 `/init` 讓它依實際程式碼補充或修正 CLAUDE.md（記得再人工審核）
- [ ] 填寫 `docs/architecture/overview.md`；新增其他文件時依 `docs/README.md` 的放置規則，並更新 `CLAUDE.md`「需要時再讀的文件」表格
- [ ] 調整 `docs/guides/ai-coding-guidelines.md` §2 專案特有禁止事項、§6 文件同步對照
- [ ] 調整 `REVIEW.md`：品質順序、專案特有的 Important 條件、不審查的目錄、`review-scope` 層級
- [ ] 使用 GitHub PR review（完整步驟與排錯見 `docs/guides/ai-coding-guidelines.md`「PR 自動 review」）：
  - 安裝 Claude GitHub App 並在 repo secrets 設定 `CLAUDE_CODE_OAUTH_TOKEN`：執行 `/install-github-app`（不要選它提議的 review workflow），或手動安裝 https://github.com/apps/claude 再用 `claude setup-token` 產生 token；只設 secret 沒裝 App 會出現 401
  - `REVIEW.md` 要合併進 main 後才生效（規則讀 base 分支）
  - 每個 PR 自動跑最多 3 輪；要再跑一輪時移除後重新加上 `claude-review` label
  - 要擋合併：依 `docs/guides/ai-coding-guidelines.md`「CI 與分支規則」設定 branch ruleset，required checks 為 `check`（`ci.yml`）與 `summary`（有檔案沒審完時會失敗）
- [ ] 把 `.github/CODEOWNERS` 的 `@<owner>` 換成實際帳號；多人協作時在 ruleset 勾選 Require review from Code Owners（單人開發不勾，否則無法合併自己的 PR）
  - 改了 workflow 的 PR 本身不會被 review，改 workflow 要單獨開 PR
- [ ] 視需要在 `.mcp.json` 加入 MCP 伺服器（GitHub、PostgreSQL…）
- [ ] 第一次使用時執行 `/hooks` 確認 hooks 已載入
- [ ] 執行 `claude-starter user install` 部署全域設定（每台電腦一次；`uv tool upgrade` 後再執行）

## 日常流程

| 階段 | 做法 |
|---|---|
| 規劃 | `/plan-feature <需求描述>` → 產出 `docs/specs/<slug>.md` → 你確認 |
| 驗收測試 | `/plan-feature` 把自動驗證的 AC 寫成 `tests/acceptance/<slug>/` → 你審閱後獨立 commit；之後寫入該資料夾一律詢問 |
| 實作 | 依 checkpoint 逐步實作，每個 checkpoint 跑完驗證、符合預期結果才進下一步；大改動先開 Plan mode（Shift+Tab） |
| 測試 | 請 test-writer agent 補測試，或在計畫中採 TDD |
| 驗證 | verifier agent 執行 `scripts/check.sh`，PASS 才算完成；`/verify-app` 實際啟動應用並執行手動驗收條件 |
| 雲端 / Projects | 依 `docs/guides/cloud-environment.md` 設定雲端環境；Project 用 `docs/agents/project-instructions.md` 的指示與派工範本 |
| 審查 | 正式審查在 PR 上由 GitHub workflow 進行；commit 前想先看時自己輸入 `/code-review`（選用） |
| 交付 | `/ship-pr` → `/steward +github-actions`，見下方「交付流程」 |
| 記錄 | 任務告一段落時 `/progress`；新 session 開頭請 Claude 讀 `docs/progress.md` |

## 交付流程：`/ship-pr` → `/steward +github-actions`

| 階段 | 做法 | 負責 |
|---|---|---|
| commit 前（選用） | `/code-review`，想先看一下時才跑 | 你自己輸入 |
| commit、push、開 PR | `/ship-pr`：確認範圍並等你同意 → 檢查機密路徑與 diff 內容 → 跑 `scripts/check.sh` → 以明確路徑 commit → push → `gh pr create` | 本模板的 skill |
| 正式審查 | `.github/workflows/claude-code-review.yml`（PR 開啟與每次 push 觸發，自動最多 3 輪） | GitHub workflow |
| 修 CI 與審查意見 | `/steward +github-actions`：只開 watch（最多 7 天），不在本地審查；規則見 `.claude/skills/steward/SKILL.md` | 你自己輸入 |
| 合併 | — | 你 |

為什麼不用內建 `/ship`：它開 PR 後一定會在本地跑一次 `/code-review`（沒有參數可以跳過），與 GitHub workflow 重複；而且它會把工作區所有未提交的變更一起 commit，判斷機密只看檔名。模板的 `skillOverrides` 把它關掉（`ship-local: off`）。

為什麼 watch 要加 `+github-actions`：workflow 的 inline comment 與摘要由 `github-actions[bot]` 發出，watch 預設只處理有 write 權限的人與 Claude 的 bot 的留言，不加就讀不到正式審查的 findings（GitHub 上填 username，不加 `[bot]`）。

使用方式：

1. 在功能分支完成修改（在 main 上時 `/ship-pr` 會提議分支名稱，同意後才建立）
2. 選用：輸入 `/code-review` 先看一下（不審尚未追蹤的新檔；要審新檔時用 `/code-review <path>` 或先 `git add -N <file>`）
3. 輸入 `/ship-pr`（可加 commit 的補充說明）
4. 檢查 Claude 列出的範圍：分支、要 stage 的檔案、commit 訊息草稿、push 目標、PR 標題與描述。回「照此範圍執行」才會開始寫入；要調整就直接說，它會重新列出再問一次
5. Claude 依序 stage → 顯示 staged diff → 跑 Quality Gate（失敗會先修正）→ commit → push → 開 PR（`gh pr create` 會再經過 permission 詢問）
6. 工作區還有未提交檔案時，Claude 會列出來並給你 `git stash push -u -- <file>`，請**自己**執行（避免 watch 推修正時混進去）
7. 看到 PR 連結後輸入 `/steward +github-actions`；正式審查約 3 分鐘後在 PR 上開始，watch 結束後自己決定是否合併

前置：Claude Code v2.1.333 以上、`gh` 2.63 以上並完成 `gh auth login`、git 2.38 以上；開沙箱的機器 remote 要用 HTTPS。專案若裝了 git hooks（例如 pre-commit 框架），watch 期間 Claude 無法自動推送修正（全域的 `block_dangerous_bash.py` 會擋），要由你在 session 中下訊息觸發。

watch 的前提：專案 `.claude/settings.json` 不能有 Bash 的 PreToolUse hook，否則 `/steward` 拒絕啟動。所以危險指令 guard `block_dangerous_bash.py` 放在全域層，每台電腦要先執行一次 `claude-starter user install`。

## 新增技術棧

1. `cp -r stacks/_template stacks/<new-stack>`
2. 填寫 `CLAUDE.stack.md` 的「環境與指令」「目錄」「技術棧規則」（標題要與 base 一致才會取代佔位）
3. 在 `settings.stack.json` 加入該技術棧的 `permissions.allow` 與 hooks
4. 在 `gitignore` 列出該技術棧的產物與快取；在 `review-scope.txt` 設定核心程式目錄與 lockfile；在 `codeowners.txt` 列出影響檢查或依賴的設定檔
5. 填寫 `scripts/check.sh`（Quality Gate 唯一入口，Stop hook、verifier、CI 共用）與 `github/workflows/ci.yml` 的環境設定步驟
6. 在 `hooks/` 放格式化等腳本（參考 `python-fastapi/hooks/ruff_format.py`）
7. 需要時加入 `skills/`、`agents/`、`rules/`（路徑範圍規則，frontmatter 寫 `paths`）子資料夾，`claude-starter` 會自動複製到 `.claude/` 下
8. 本機測試：`python3 init.py <new-stack> <暫存資料夾>`（直接讀 repo 內的模板，不用重新安裝）
9. 合併進 main 後，各台電腦執行 `uv tool upgrade claude-starter` 取得新模板；要發布固定版本時，更新 `src/claude_starter/__init__.py` 的 `__version__` 並打 git tag

## 升級既有專案

### claude-starter update（建議）

```bash
uv tool upgrade claude-starter
cd my-project
claude-starter doctor                 # 先看專案與這台電腦的狀態（只讀）
claude-starter update                 # 只印計畫，不寫入
claude-starter update --json          # 計畫輸出成 JSON
claude-starter update --apply         # 在新分支 chore/claude-starter-v<版本> 套用並 commit
claude-starter update --to v0.2.0     # 更新到指定的 tag 或 commit（預設為目前安裝的版本）
claude-starter update --assume-ref auto            # 沒有 lock 的舊專案：在模板歷史中反推基準
claude-starter update --apply --backup-dir ../bk   # 非 git 專案：先備份再寫入
claude-starter update --apply --prune-settings     # 一併移除新版已拿掉的權限規則與 hook
```

update 比對三件事：lock 記的 hash、磁碟上的檔案、目前安裝的新版模板。

| 情況 | 動作 |
|---|---|
| 新版新增、專案沒有 | 寫入 |
| 未修改、模板有變 | 直接更新 |
| 已與新版相同 | 只更新 lock |
| 使用者改過、模板沒變 | 不動 |
| 使用者改過、模板也有變 | 三方合併：乾淨就寫入原檔；有衝突或取不到基準時不動，新版另存 `<檔名>.starter-new`（不把衝突標記寫進原檔） |
| 新版新增、但專案已有不同內容的同名檔 | 不動，另存 `.starter-new` |
| 新版已移除：未修改 / 已修改 | 刪除 / 不動 |
| 使用者已刪除 | 不補回 |
| `preexisting`、`settings.local.json`、`CLAUDE.local.md` | 永遠不動 |

**合併基準**：依序用檔案記的 `base`、lock 的 `source.commit`（`dirty` 時不用）、tag `v<lock 版本>`。在 `~/.cache/claude-starter/`（`CLAUDE_STARTER_CACHE` 可改）維護來源 repo 的 `--filter=blob:none` 快取 clone，缺少該 commit 才 fetch，之後可離線執行；用 `git worktree` 取出舊版並執行它的 `init.py` 產生舊版模板（會執行該 commit 的程式碼），選用 hook 用 `git show` 取檔。只有需要合併時才取得基準。CLAUDE.md 依 `##` 段落合併：使用者沒動過的段落換成新版、模板沒變的段落保留、模板新增的段落插在對應位置；兩邊都改過的段落才需要基準做段落內合併，合不了就整個檔案另存 `.starter-new` 並列出衝突段落。

**版本遷移**：每個版本在 `src/claude_starter/migrations/<版本>.json` 記錄改名、刪除的檔案與拿掉的 settings 項目。update 依版本順序套用 lock 版本（不含）到目標版本（含）之間的所有遷移檔，各版的 `notes` 印在計畫最上方。改名的檔案未修改才搬到新路徑；被改過或新路徑已存在時保留舊檔並列出。給人讀的版本紀錄在 `CHANGELOG.md`。

`settings.json` 與 `.gitignore` 維持只增不減的合併；舊版加過、新版拿掉的規則與 hook 只列在計畫中，加 `--prune-settings` 才移除（使用者自己加的規則不受影響）。

**沒有 lock 的舊專案**（或重跑時記為 `unknown` 的檔案）：預設一律不動，只新增缺少的檔案。`--assume-ref <commit 或 tag>` 以該版模板為基準（例如從專案的 git log 找出當初套用模板的日期，對應到 Claude-Starter 當天的 commit）；`--assume-ref auto` 對每個直接複製的模板檔，在模板歷史中找完全相同的版本（確定未修改），沒有就取差異最小的版本並標為「推測」，CLAUDE.md、REVIEW.md、CODEOWNERS 採用其他檔案最常對到的 commit。反推結果先印在計畫中，`--apply` 後才寫入 lock；不滿意時改用 `--assume-ref <commit>` 指定。

`--apply` 前置檢查：git 專案必須工作目錄乾淨、目標分支不存在；非 git 專案必須加 `--backup-dir`（會被修改或刪除的檔案先複製到 `<dir>/backup-<時間>/`，並列出這次新增的檔案供回復；git 專案不使用它）。任一不符就不寫任何檔案。套用後若有 `scripts/check.sh` 會執行一次並印出結果（只報告；`--no-check` 略過），再 commit 成 `chore: update claude-starter templates to v<版本>`（`--no-commit` 略過）。`.starter-new` 也一併 commit，比對合併進原檔後刪除。不要這次更新：`git switch - && git branch -D <分支>`。

### claude-starter doctor

在專案內執行，只讀不寫，逐項輸出 OK / WARN / FAIL；任一 FAIL 就 exit 1，可放進 CI。預設不連網路，加 `--online` 才用 `git ls-remote` 查最新版 tag。

| 檢查 | WARN / FAIL |
|---|---|
| 模板版本 | lock 版本落後已安裝的工具（WARN，列出各版 notes） |
| 最新版 | `--online` 時有更新的 tag（WARN） |
| lock 檔 | 不存在（WARN，提示 `--assume-ref auto`）；無法解析（FAIL） |
| 全域層 | 未部署或有漂移（WARN） |
| 全域 hook 的 Python | `claude-starter.json` 記的路徑不存在（FAIL） |
| Bash guard | 全域層未部署（FAIL；只有 `settings.local.json` 註冊時 WARN），或專案共用的 settings 註冊了 guard（FAIL） |
| `sh` | 找不到（FAIL；Windows 需要 Git for Windows） |
| 沙箱依賴 | Linux / WSL2 缺 `bwrap` 或 `socat`（WARN） |
| 待處理檔案 | 還有 `.starter-new`（WARN，列出清單） |

### 重跑 claude-starter

重新執行 `claude-starter` 會建立或更新 `.claude/claude-starter.lock.json`（被略過的檔案保留原本的 hash，供之後的 `claude-starter update` 判斷哪些檔案被改過），並把新的權限與 hook 註冊合併進既有的 `.claude/settings.json`；其他已存在的檔案仍不會被覆蓋，需要時加 `--force`（`--force` 也不會覆蓋 `settings.json`，一樣是合併）。

`CLAUDE.md` 等其他檔案的模板更新不會自動進入既有專案，需要時手動合併，例如：

- CLAUDE.md 新增的 `## Quality Gate` 段落（檢查指令的唯一來源，`/ship-pr`、verifier 都依賴它）
- python-fastapi 的 Quality Gate ruff 指令改為只檢查 `app tests`（不要用 `.`：會依專案設定檢查並改寫 `.claude/hooks`）
- skill 改名：`.claude/skills/ship/` → `ship-pr/`、`review/` → `review-changes/`（同步修改 SKILL.md 的 `name:` 與 CLAUDE.md 中的指令名稱）；舊名稱與 Claude Code 內建的 `/ship`、`/review` 衝突，自訂版本不會載入
- 交付流程改為 `/pre-ship` → 內建 `/ship`（2026-12-20）：
  - 刪除 `.claude/skills/ship-pr/`，從新模板複製 `.claude/skills/pre-ship/` 與 `.claude/skills/steward/`（watch 規則）
  - `scripts/check.sh` 最前面加上機密內容掃描（從新模板複製；若已自訂，把掃描段落貼到 `cd` 之後）
  - `.claude/hooks/block_dangerous_bash.py` 換成新版（watch 的 `core.hooksPath=/dev/null` 例外）
  - CLAUDE.md「需要時再讀的文件」的交付列改成新模板的兩列（`/pre-ship`、`steward`）
- 審查分工改為「GitHub workflow 正式審查、本地 `/code-review` 選用」，交付改為 `/ship-pr` → `/steward +github-actions`（2026-12-20）：
  - 刪除 `.claude/skills/pre-ship/` 與 `.claude/skills/review-changes/`，從新模板複製 `.claude/skills/ship-pr/`，並更新 `.claude/skills/steward/SKILL.md`
  - 重新執行 `claude-starter` 會把 `skillOverrides`（`ship-local: off`、`code-review: user-invocable-only`）逐項合併進 `.claude/settings.json`，既有的同名項目保留
  - `.claude/agents/code-reviewer.md`、`security-reviewer.md` 的 description 改為「使用者指名時才委派」
  - CLAUDE.md：「需要時再讀的文件」的 REVIEW.md 列與交付列換成新模板版本，「工作方式」加上審查那一行；`REVIEW.md` 開頭「本檔同時供…」一句換成新版
- `block_dangerous_bash.py` 移到全域層（2026-12-21；專案層的 Bash hook 會讓 `/steward` 拒絕啟動）：
  - 先在 claude-starter repo 執行 `scripts/install_user.py install`，再對專案重跑 `claude-starter`：偵測到全域已部署時，會從專案 `.claude/settings.json` 移除舊的 `block_dangerous_bash.py` 註冊；全域未部署時保留並警告
  - 之後可手動刪除專案的 `.claude/hooks/block_dangerous_bash.py`（產生器不刪檔）
  - 重跑不會覆蓋既有文件，要從新模板手動複製（否則文件仍寫著專案層有 guard）：`core/.claude/hooks/README.md` → `.claude/hooks/README.md`、`core/docs/security/security-model.md` → `docs/security/security-model.md`、`stacks/<stack>/docs/guides/cloud-environment.md` → `docs/guides/cloud-environment.md`
- `block_dangerous_bash.py` 新增「在 main / master 上 commit 就阻擋」（2026-12-21 起改為全域層，見上一項）
- 新增的 `.claude/agents/verifier.md`、`.claude/hooks/README.md`、`docs/security/`：在空資料夾套用一次後複製過去

## 開發 Starter 本身

```bash
uv sync --group dev                              # 安裝 pytest、ruff（dev group，不影響 runtime 依賴）
uv run python scripts/verify.py verify           # 完整 Quality Gate（CI 執行的就是這個）
uv run python scripts/verify.py test             # 全部 pytest
uv run python scripts/verify.py lint             # ruff check（只檢查）
uv run python scripts/verify.py format-check     # ruff format --check（只檢查）
uv run python scripts/verify.py validate-template  # 模板結構、skill / agent contract
```

- 修正 lint / 格式：`uv run ruff check --fix . && uv run ruff format .`（會修改檔案，不在 verify 中執行）
- 只跑 hooks 並列出已知限制（xfail）：`uv run pytest tests/hooks -rx`
- PR 自動 review：本 repo 用 core 的 review 流程審自己的 PR。`.github/workflows/claude-code-review.yml` 是 `core/.github/workflows/claude-code-review.yml` 的副本（只有 `REVIEW_SCRIPTS` 指向 `core/.github/scripts`），改 workflow 時先改 core 版本再同步，`tests/ci/test_review_workflow.py` 會檢查；審查規則在根目錄 `REVIEW.md`（不是模板 `core/REVIEW.md`）。需要安裝 Claude GitHub App 並設定 repo secret `CLAUDE_CODE_OAUTH_TOKEN`（見 `core/docs/guides/ai-coding-guidelines.md`「PR 自動 review」）

- 測試只在 tmp 目錄產生檔案；`tests/conftest.py` 會在 session 結束時比對 `core/`、`stacks/`、`src/` 等檔案的 SHA-256，測試改到 repo 就失敗
- 刻意修改 `core/CLAUDE.base.md` 或 `stacks/python-fastapi/CLAUDE.stack.md` 後，執行 `uv run python tests/fixtures/regen_golden.py` 更新 golden 檔，並檢查 diff
- CI：`.github/workflows/ci.yml`（ubuntu + windows × Python 3.9 / 3.13，執行 `verify`）；`core/.github/` 是給使用者專案的模板，不會在本 repo 執行
- 規格與計畫：`docs/specs/`；待手動驗證項目：`docs/testing/manual-verification.md`
- 發版：改 `src/claude_starter/__init__.py` 的 `__version__` → 新增 `src/claude_starter/migrations/<版本>.json`（沒有變動也放空清單）→ 在 `CHANGELOG.md` 加一段 → 跑 verify → 合併後在 main 打 tag `v<版本>` 並 push（`update` 取得合併基準時用到）。`tests/test_packaging.py` 檢查遷移檔與 CHANGELOG 的版號
- 修改 `core/.claude/skills/` 或其依賴的 agent / 規則後，依 `docs/testing/skill-evals/` 的 scenario 重跑回歸評估（人工，每個 scenario 至少 2 次），結果寫進 `results/`

## 節省 token 的原則（維護模板時請遵守）

- CLAUDE.md 控制在 100 行內，只寫 Claude 從程式碼看不出來的事；細節放 `docs/`，CLAUDE.md 只留「需要時再讀」的指標
- `@path` 引用會在**每次** session 載入；只有每次都需要的檔案才用 `@`，其餘寫成「需要時讀 docs/xxx.md」
- 流程性的說明放 skills（呼叫時才載入），不要塞進 CLAUDE.md
- linter / formatter 會處理的事不要寫成規則，交給 hooks
- 用 `/context` 檢查 memory files 佔比，超過 5–10% 就拆分
