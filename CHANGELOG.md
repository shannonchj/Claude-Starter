# Changelog

給人讀的版本紀錄，格式依 [Keep a Changelog](https://keepachangelog.com/zh-TW/1.1.0/)，版號依 [Semantic Versioning](https://semver.org/lang/zh-TW/)（0.x 階段以第二位數字表示含行為變更的新功能）。

`claude-starter update` 讀的是 `src/claude_starter/migrations/<版本>.json`（改名、刪除、移除的 settings 項目），不是本檔。發版時兩者一起更新，`tests/test_packaging.py` 檢查本檔最新版號與 `__version__` 一致。

## [Unreleased]

### 新增

- `python-fastapi` 的 CI 新增 `audit` job：用 `pip-audit` 掃描 `uv.lock` 的已知漏洞，只提醒不擋合併；不放進 `check.sh`，本機的 Quality Gate 不變

### 變更

- Project instructions 範本涵蓋從規劃到開 PR 的完整流程：規格與驗收測試一次確認、核准後不再中斷、開一般 PR，並列出與本機流程的差異
- branch ruleset 建議分成單人與多人：單人開發不要求核准與 Code Owners，否則無法合併自己的 PR

### 修正

- 雲端環境說明：PostgreSQL 已預先安裝，但每個 session 都要重新啟動（環境快取不保留執行中的程序）

## [0.2.0] - 2026-12-21

### 新增

- `claude-starter update`：比對 lock 檔、模板與專案，先印出計畫；`--apply` 在新分支 `chore/claude-starter-v<版本>` 寫入並 commit。兩邊都改過的檔案用三方合併，衝突時另存 `<檔名>.starter-new`，不在原檔寫入衝突標記。另有 `--json`、`--to`、`--assume-ref`、`--prune-settings`、`--backup-dir`
- `.claude/claude-starter.lock.json`：記錄模板版本、來源 commit 與每個檔案的 hash，作為 update 的依據
- `claude-starter user diff|install`：全域層（`user/`）打包進 wheel，換新電腦不必 clone。Workspace 來源可用 `--workspace-from` 指定本機資料夾或私有 git repo
- `claude-starter doctor`：檢查模板版本、lock 檔、全域層、Bash guard、`sh` 與沙箱依賴，任一 FAIL 就 exit 1
- `src/claude_starter/migrations/`：每個版本的遷移檔，update 依序套用
- 專案 `.claude/settings.json` 的 permission deny 補底：強制推送、推送到 main / master、刪除根目錄或家目錄、把權限開成 777
- `python -m claude_starter`

### 變更

- `session_start.py` 改為預設註冊，全域危險指令 guard 未部署時提醒；`--with-session-start` 不再需要（保留為不做事的參數）
- `--with-bash-guard` 改為從全域層的正本複製，並警告 `/steward` 的 watch 無法啟動
- `scripts/install_user.py` 改為轉呼叫 `claude_starter.user`，舊用法仍可執行
- 非互動環境（沒有終端機）執行 `user install` 又沒加 `--yes` 時，不等待輸入：只建立缺少的檔案，內容不同的既有檔案跳過並列出

### 注意事項

- 0.1.0 產生的專案沒有 lock 檔：先執行 `claude-starter update --assume-ref auto` 看計畫，確認後加 `--apply`
- 換新版後執行一次 `claude-starter user install`，再用 `claude-starter doctor` 檢查
- `settings.local.json` 中舊的 `session_start.py` 註冊可以刪除（專案 settings 已註冊，留著會執行兩次）
- `init.py` 會在下一個主版本移除，請改用 `claude-starter`

## [0.1.0] - 2026-12-21

### 新增

- 初始版本：`claude-starter` 把 `core/` 與 `stacks/<stack>/` 組合後套用到專案；`scripts/install_user.py` 部署全域層

[Unreleased]: https://github.com/shannonchj/Claude-Starter/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/shannonchj/Claude-Starter/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/shannonchj/Claude-Starter/releases/tag/v0.1.0
