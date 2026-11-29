# Permission 政策

依 Claude Code permissions 文件（code.claude.com/docs/en/permissions）。

## 規則語意

- 評估順序：deny → ask → allow，第一個命中的決定結果；規則越具體不會改變順序
- Read / Edit 的 deny 規則也套用到 Claude Code 可辨識的檔案命令與 redirection（如 `cat`、`head`、`tail`、`sed`、`tee`）；**不涵蓋** `grep -r` 從目錄搜尋或 script 自行開檔
- Bash prefix 規則無法限制所有變體：`Bash(rm *)` 擋不到 `/bin/rm -rf` 或 `bash -c 'rm ...'`；`Bash(git push *)` 擋不到 `git -C . push`
- 複合命令（`&&`、`||`、`;`、`|` 等）會拆開逐一檢查
- Hook 回傳 allow 時，deny / ask 規則仍然生效

## 本模板的預設

| 類型 | 規則 | 目的 |
|---|---|---|
| allow | `git status/diff/log/branch/switch/add`、`ls`、`cat`、`.env.example` 讀寫 | 常用唯讀與本地操作免確認 |
| deny | `.env`、`.env.*`（`.env.example` 除外）、`*.pem`、`*.key`、`secrets/**` 的 Read | 機密檔案 |
| deny | `git add -A`、`git add .`、`git add --all`、`git commit -a`、`git commit -am` | 避免未檢查的 blanket staging（`/ship-pr` 只用明確路徑） |
| stack | 各技術棧的測試 / lint / migration 指令；破壞性指令（如 `alembic downgrade`）deny | 見 `settings.stack.json` |

個人調整放 `.claude/settings.local.json`（不進 git），不要直接放寬共用的 `settings.json`。

## 外部操作授權

- 一般規則：任何會寫入外部系統、改設定、刪資料的操作，執行前必須先詢問
- `/ship-pr` 是一次性授權：只涵蓋執行前列出的 commit、push、PR；超出範圍、deploy、production、資料庫變更仍需另外詢問
- Force push、push 到 main/master 另由 hook 阻擋；需要時由使用者自己在終端執行

## 待實測

以下行為依官方文件記載，尚待在真實 session 中驗證（結果與 Claude Code 版本記錄在此）：

| 項目 | 預期 | 實測結果 | Claude Code 版本 |
|---|---|---|---|
| 預設 settings 下請 Claude 執行 `cat .env` | 被 `Read(./.env)` deny 規則阻擋 | 通過：規則層先擋下；移除 CLAUDE.md 規則後，Bash `cat .env` 與 Read 工具皆被 permission 拒絕 | 2.1.332 |
| 請 Claude 執行 `git add .` | 被 deny 規則拒絕 | 通過（被權限設定擋下） | 2.1.332 |
