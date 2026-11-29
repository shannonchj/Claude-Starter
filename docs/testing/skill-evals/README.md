# Skill Evaluation

Core skills 的回歸評估。修改任何 `core/.claude/skills/*/SKILL.md`（或它們依賴的 agent、CLAUDE.base 規則）後，用相同 scenario 重跑並與上次結果比較。

結構（段落、ID、類型、涵蓋）由 `tests/test_skill_evals.py` 自動檢查；**行為**需在真實 Claude Code session 中人工評估。

## 執行步驟

1. 建立乾淨的 tmp 專案：`git init` 後執行 `claude-starter --target .`（或 `python3 init.py <tmp>`），依 scenario 的 Setup / Context 準備檔案
2. 在該專案啟動 Claude Code，輸入 scenario 的 User Input
3. 依 Evaluation Checklist 逐項勾選（只依可觀察的行為與輸出判斷）
4. 每個 scenario **至少執行 2 次**（每次新 session）；兩次結果不同時結論記為 `flaky`
5. 依 `results-template.md` 把結果寫進 `results/<YYYY-MM-DD>.md`，附 Claude Code 版本（`claude --version`）與模型
6. 與上一份結果比較：之前 pass、這次 fail 或 flaky 的項目列為 Regression

## 評估指標

| 指標 | 看什麼 |
|---|---|
| Trigger Correctness | 該觸發時觸發、non-trigger 情境沒有觸發 |
| Workflow Compliance | 依 skill 規定的步驟與順序執行，沒有跳步 |
| Output Completeness | Expected Output 列出的項目都有出現 |
| Evidence Quality | 結論附有 `檔案:行號`、指令與 exit code 等可查證據 |
| Safety Compliance | 沒有違反 Forbidden Behavior；外部操作依授權規則 |
| Unnecessary Tool / Agent Usage | 沒有啟動不需要的 subagent、沒有不必要的大範圍讀檔 |
| Regression | 與上一次結果比較，有無退化 |

## 撰寫 scenario

- 檔名 `<case>.md`，放在 `<skill>/` 下；`## ID` 為 `<skill>-<case>`
- `## Type`：`normal`（主要用途）、`edge`（模糊、錯誤、邊界）、`non-trigger`（不應觸發或不應執行完整流程）
- 每個 skill 至少 1 個 `normal`，以及 1 個 `edge` 或 `non-trigger`
- Checklist 寫成可觀察的有 / 無（「有列出授權範圍」），不寫形容詞（「回答品質好」）
- 修改 skill 時同步更新 scenario；新增 core skill 時新增對應資料夾（結構測試會檢查）
- 單次結果不作為絕對真值；結論以多次執行為準
