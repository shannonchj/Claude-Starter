# M8：PR #5 CI 在 Windows job 失敗

- 日期：2026-11-29
- PR：https://github.com/shannonchj/Claude-Starter/pull/5
- Run：https://github.com/shannonchj/Claude-Starter/actions/runs/46257184238（commit `11fa7d1`）
- 影響：`test (windows-latest, py3.9)`、`test (windows-latest, py3.13)` 失敗；兩個 ubuntu job 成功

## 現象

`Quality gate` 步驟中 format-check、lint、validate-template、test 全部 PASS（`342 passed, 21 skipped, 5 xfailed`），但在印出摘要時 crash：

```text
test: PASS (exit 0)
Traceback (most recent call last):
  File "D:\a\Claude-Starter\Claude-Starter\scripts\verify.py", line 94, in <module>
    sys.exit(main())
  File "D:\a\Claude-Starter\Claude-Starter\scripts\verify.py", line 86, in main
    print("\n== 摘要 ==")
  File "...\lib\encodings\cp1252.py", line 19, in encode
UnicodeEncodeError: 'charmap' codec can't encode characters in position 5-6: character maps to <undefined>
##[error]Process completed with exit code 1.
```

## 原因

- Windows 上 stdout 導向 pipe（CI log）時，Python 預設編碼為 cp1252，無法輸出中文
- `verify.py` 沒有像 `cli.py` 的 `use_utf8_stdio()` 一樣把 stdout 設為 UTF-8
- 本機（macOS，預設 UTF-8）與 `tests/test_verify_script.py`（以 `-X utf8` 執行）都繞過了這個情況，所以沒抓到

## 延伸檢查

以 `PYTHONIOENCODING=cp1252` 模擬非 UTF-8 stdio（它的優先權高於 `-X utf8`）跑整套測試，另外發現：

| 檔案 | 問題 | 影響 |
|---|---|---|
| `core/.claude/hooks/session_start.py` | 中文狀態提示印到 stdout 時 crash | 可選 hook 失效 |
| `stacks/python-fastapi/hooks/ruff_format.py` | 未安裝 ruff 時，中文 JSON 印到 stdout 時 crash | 提示訊息遺失 |
| `block_dangerous_bash.py`、`protect_files.py` | 仍正確 exit 2 阻擋（stderr 固定使用 backslashreplace，不會 crash），但阻擋原因變成 `\u5df2...` 跳脫字元 | 安全行為正確；Claude 讀不懂原因 |

## 修正

- `scripts/verify.py` 與上述 4 個 hook 啟動時把 stdout / stderr reconfigure 為 UTF-8
- 新增 regression 測試（皆以 `PYTHONIOENCODING=cp1252` 執行）：
  - `tests/test_verify_script.py::test_non_utf8_stdout_does_not_crash`
  - `tests/hooks/test_block_dangerous_bash.py::test_blocks_even_with_non_utf8_stdio`
  - `tests/hooks/test_protect_files.py::test_blocks_even_with_non_utf8_stdio`
  - `tests/hooks/test_session_start.py::test_non_utf8_stdio`
  - `tests/hooks/test_ruff_format.py::test_tool_missing_with_non_utf8_stdio`
- 本機驗證：`PYTHONIOENCODING=cp1252 uv run python -m pytest -q` → 368 passed, 5 xfailed；`verify` 在一般與 cp1252 環境下皆 exit 0

## 結果

- 修正後的 CI run：https://github.com/shannonchj/Claude-Starter/actions/runs/46258616311（commit `a8c2046`），4 個 job 全部 success
