"""版本遷移清單：每次發版在本資料夾加 `<版本>.json`（沒有變動也放空清單），給 `claude-starter update` 讀。

格式：
    {
      "version": "0.3.0",
      "renamed": [{"from": "<舊路徑>", "to": "<新路徑>"}],
      "removed": ["<路徑>"],
      "settings_removed": {"hooks": ["<腳本>.py"], "permissions": {"allow": ["<規則>"]}},
      "notes": "給人讀的一句說明"
    }

update 依版本順序套用 lock 版本（不含）到目標版本（含）之間的所有遷移檔；檔案未修改才改名或刪除。
給人讀的變更紀錄在 repo 根目錄的 CHANGELOG.md。只用標準庫。
"""

import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
VERSION = re.compile(r"^\d+(\.\d+)*$")


def parse_version(text):
    """'0.2.0' → (0, 2, 0)；不是版本號（例如 commit 或 None）回傳 None。"""
    if not isinstance(text, str):
        return None
    text = text.removeprefix("v")
    return tuple(int(part) for part in text.split(".")) if VERSION.match(text) else None


def load_all():
    """所有遷移檔，依版本由舊到新。"""
    items = []
    for path in HERE.glob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        version = parse_version(data.get("version"))
        if version is None or data["version"] != path.stem:
            raise ValueError(f"遷移檔 {path.name} 的 version 與檔名不符")
        items.append((version, data))
    return [data for _, data in sorted(items, key=lambda item: item[0])]


def between(old, new):
    """old（不含）到 new（含）之間的遷移檔；任一邊不是版本號時回傳 []（無法判斷範圍）。"""
    start, end = parse_version(old), parse_version(new)
    if start is None or end is None:
        return []
    return [m for m in load_all() if start < parse_version(m["version"]) <= end]
