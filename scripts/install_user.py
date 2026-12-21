#!/usr/bin/env python3
"""舊用法相容入口：部署邏輯在 src/claude_starter/user.py（`claude-starter user diff|install`）。

clone 後仍可執行 `py -3 scripts/install_user.py diff|install ...`；verify.py 以檔案路徑載入本模組並呼叫 drift()。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from claude_starter import user
from claude_starter.user import drift, main

__all__ = ["drift", "main", "user"]

if __name__ == "__main__":
    sys.exit(main())
