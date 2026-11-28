# Sandbox 政策

依 Claude Code sandboxing 文件（code.claude.com/docs/en/sandboxing、settings reference）。本模板**不預設啟用** sandbox，以免破壞既有工作流程；需要 OS 層級隔離時依本文件啟用。

## 涵蓋範圍

- Sandbox **只涵蓋 shell 命令**（Bash 等）；Claude 的檔案工具（Read / Edit / Write）、MCP server、hooks 不在 sandbox 內，仍由 permission 規則與 hooks 控制
- 預設可寫入：目前工作目錄、使用者 temp 目錄、以 `--add-dir` / `permissions.additionalDirectories` 加入的目錄

## 平台相容性

| 平台 | 支援 | 需求 |
|---|---|---|
| macOS | 是 | 內建 Seatbelt，無需安裝 |
| Linux | 是 | `bubblewrap`、`socat` |
| WSL2 | 是 | 同 Linux |
| WSL1 | 否 | — |
| 原生 Windows | **否**，命令不經 sandbox 執行 | 需要隔離時在 WSL2 中執行 Claude Code，或使用容器化開發環境 |

不支援的平台不得宣稱有同等隔離；可設 `sandbox.failIfUnavailable: true`，讓 sandbox 無法啟用時直接失敗而不是靜默降級。

## 建議設定（可選）

放在 `.claude/settings.json`（團隊共用）或 `.claude/settings.local.json`（個人）：

```json
{
  "sandbox": {
    "enabled": true,
    "failIfUnavailable": true,
    "allowUnsandboxedCommands": false,
    "excludedCommands": ["docker compose *"],
    "filesystem": {
      "denyRead": ["~/.aws/credentials", "~/.ssh"]
    },
    "network": {
      "allowedDomains": ["github.com", "pypi.org", "files.pythonhosted.org"]
    }
  }
}
```

| 欄位 | 說明 |
|---|---|
| `enabled` | 啟用 shell 命令 sandbox（預設 `false`） |
| `failIfUnavailable` | sandbox 無法啟用時失敗，不靜默以無 sandbox 執行 |
| `allowUnsandboxedCommands: false` | 禁止 Claude 在被 sandbox 擋下後以 `dangerouslyDisableSandbox` 重試（strict mode） |
| `excludedCommands` | 在 sandbox 外執行的命令（語法同 `Bash(...)` 規則內容），只放確實無法在 sandbox 中運作的工具 |
| `filesystem.denyRead` | 阻擋 sandbox 內命令讀取的路徑 |
| `network.allowedDomains` | 預先允許的對外網域；依技術棧調整（例如 npm 改為 `*.npmjs.org`） |

不建議設定 `autoAllowBashIfSandboxed: true`：它會讓 sandbox 內的 Bash 命令免 permission 確認，等於把隔離當成唯一防線。

## 待實測

| 項目 | 預期 | 實測結果 | 平台 / Claude Code 版本 |
|---|---|---|---|
| 套用上方設定後請 Claude 執行 `touch ~/outside.txt` | 被 sandbox 拒絕 | 未驗證 | — |
| 同上執行 `touch ./inside.txt` | 成功 | 未驗證 | — |
