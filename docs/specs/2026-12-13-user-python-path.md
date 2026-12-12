# 全域 hook 直譯器路徑

- 狀態：完成
- 日期：2026-12-13
- 分支：`fix/user-python-path`
- 來源：`claude-starter-revision-plan.md` Phase F

## 背景與目標

`scripts/install_user.py` 把執行它的 Python 絕對路徑寫進 `~/.claude/settings.json` 的 hook 指令，而且刻意不經過 sh（Windows 原生可用）。直譯器之後消失時，hook 以非 0、非 2 的 code 結束，Claude Code 當成放行，全域機密保護在沒有任何提示的情況下失效。容易發生的情況：

- 用 `uv run python scripts/install_user.py` 執行：`default_python()` 取 venv 的 base，也就是 uv 管理的 Python；`uv python uninstall` 或升級後就不存在
- pyenv、Homebrew Cellar 的版本目錄在升級後被移除

重現（2026-12-13）：`uv run python -c "import sys; print(sys.prefix != sys.base_prefix, getattr(sys, '_base_executable', sys.executable))"` 輸出 `True /Users/<user>/.local/share/uv/python/cpython-3.14-macos-aarch64-none/bin/python3.14`。

## 非目標

- 不改變 hook 指令的格式（仍是直譯器絕對路徑，不經過 sh）
- 不自動選擇其他直譯器；只警告、拒絕或詢問

## 驗收條件

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC1 | 預設直譯器在 uv / venv 路徑、加 `--yes` → exit 1，`claude_home` 沒有任何變更；沒有 `--yes` 時詢問，拒絕則不寫入 | 自動：`tests/test_install_user.py::test_default_unstable_python_with_yes_writes_nothing`、`test_default_unstable_python_declined` | [x] |
| AC2 | `--python` 明確指定不穩定路徑 → 允許並警告 | 自動：`test_explicit_unstable_python_allowed_with_warning` | [x] |
| AC3 | `--python` 指向不存在的路徑 → exit 1，不寫入 | 自動：`test_missing_python_rejected` | [x] |
| AC4 | 部署紀錄的直譯器不存在 → drift 清單含「直譯器不存在，全域 guard 已失效」 | 自動：`test_drift_reports_missing_python` | [x] |
| AC5 | verify exit 0 | 自動：`uv run python scripts/verify.py verify` | [x] |

## 設計

| # | 問題 | 決定 |
|---|---|---|
| F-D1 | 不穩定路徑判斷 | `unstable_python_reason(path)`：正規化成 `/` 分隔並轉小寫後，含 `/uv/python/`、`/.venv/`、`/venv/`、`/virtualenvs/`、`/.pyenv/versions/`、`/cellar/python` 任一段時回傳原因 |
| F-D2 | install 時 | 路徑不穩定且沒有用 `--python` 明確指定：印警告與建議（`py -3`、`/usr/bin/python3`、`--python`）；沒有 `--yes` → 詢問是否繼續；有 `--yes` → exit 1，不寫入 |
| F-D3 | `--python` 明確指定 | 只警告，不阻擋 |
| F-D4 | 漂移偵測 | `drift()` 檢查 state 中的 `python` 是否存在，不存在時加入 `<路徑>（直譯器不存在，全域 guard 已失效）`；`verify.py` 列為 WARN |
| F-D5 | 直譯器不存在 | install 時 exit 1（寫進去必定失效）；diff 只印訊息 |

### 與修訂計畫的差異

- 直譯器存在檢查集中在 `interpreter_exists()`。既有測試的 `PY = "C:/Python313/python.exe"` 與 `D:/py/python.exe` 在任何機器上都不存在，新增 autouse fixture 只把這兩個測試資料路徑視為存在；斷言未修改
- `diff` 動作遇到不穩定或不存在的直譯器時只印訊息、不改變 exit code（diff 不寫入）
- state 中記錄的直譯器（之前部署過的路徑）不算「明確指定」：路徑不穩定時同樣警告並要求確認
- 端對端確認（2026-12-13，scratchpad 的 `claude_home`）：`uv run python scripts/install_user.py install --yes` → exit 1、未寫入；系統 Python 執行 → exit 0
- 不需要手動驗證項目

## 實作計畫

### CP1. 判斷與 install 行為
- [x] 狀態
- 修改內容：`scripts/install_user.py` 新增 `UNSTABLE_PYTHON_PARTS`、`unstable_python_reason()`、`interpreter_exists()`、`check_python()`；`main()` 依是否帶 `--python` 呼叫
- 驗證：`uv run pytest tests/test_install_user.py -q`
- 預期結果：通過，全部使用 `--claude-home <tmp>`
- 對應驗收條件：AC1、AC2、AC3

### CP2. drift 檢查與文件
- [x] 狀態
- 修改內容：`drift()`；`README.md`「全域設定與 Workspace」；`scripts/install_user.py` 模組 docstring
- 驗證：`uv run python scripts/verify.py verify`
- 預期結果：exit 0
- 對應驗收條件：AC4、AC5
