"""共用 fixtures。

- repo_untouched：整個測試 session 前後比對模板與原始碼的 SHA-256，確保測試沒有改到 repo。
- fake_templates：在 tmp 建立最小 core/ + stacks/demo/，並把 cli 的模板路徑指過去。
- run_hook：以子程序執行 hook，只餵 JSON，不執行任何被測命令。
"""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from claude_starter import cli

WATCHED = ("core", "stacks", "src", "user", "init.py", "pyproject.toml")


def _snapshot():
    digests = {}
    for name in WATCHED:
        root = REPO / name
        paths = [root] if root.is_file() else sorted(root.rglob("*"))
        for p in paths:
            if p.is_file() and "__pycache__" not in p.parts and p.name != ".DS_Store":
                digests[p.relative_to(REPO).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return digests


@pytest.fixture(scope="session", autouse=True)
def repo_untouched():
    before = _snapshot()
    yield
    after = _snapshot()
    changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    assert not changed, f"測試修改了 repo 內的檔案：{changed}"


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def fake_templates(tmp_path, monkeypatch):
    """最小模板根目錄：core/ 與 stacks/demo/、stacks/_template/。"""
    root = tmp_path / "templates"
    core = root / "core"
    write(
        core / "CLAUDE.base.md",
        "# CLAUDE.md\n\n## 環境與指令\n- 佔位\n\n<!-- @@STACK@@ -->\n\n## 核心規則\n- 規則\n",
    )
    write(core / "REVIEW.md", "# Review\n\n```review-scope\nplaceholder/**\n```\n")
    write(core / ".gitignore", "# 機密\n.env\n")
    write(core / "docs" / "README.md", "docs\n")
    write(
        core / ".claude" / "settings.json",
        json.dumps(
            {
                "permissions": {"allow": ["Bash(ls:*)"]},
                "hooks": {
                    "PreToolUse": [
                        {
                            "matcher": "Bash",
                            "hooks": [
                                {"type": "command", "command": "python3 -X utf8 core_hook.py"}
                            ],
                        }
                    ]
                },
            }
        ),
    )
    write(core / ".claude" / "hooks" / "core_hook.py", "print('core')\n")
    demo = root / "stacks" / "demo"
    write(demo / "CLAUDE.stack.md", "## 環境與指令\n- demo 指令\n\n## Demo 規則\n- demo\n")
    write(demo / "review-scope.txt", "# 註解\napp/**\n")
    write(demo / "gitignore", "# Demo\n.demo-cache/\n")
    write(
        demo / "settings.stack.json",
        json.dumps({"permissions": {"allow": ["Bash(demo:*)"]}, "_comment": "x"}),
    )
    write(demo / "hooks" / "demo_hook.py", "print('demo')\n")
    write(
        demo / "skills" / "demo-skill" / "SKILL.md", "---\nname: demo-skill\ndescription: d\n---\n"
    )
    write(demo / "agents" / "demo-agent.md", "agent\n")
    write(root / "stacks" / "_template" / "CLAUDE.stack.md", "## x\n")
    monkeypatch.setattr(cli, "CORE", core)
    monkeypatch.setattr(cli, "STACKS", root / "stacks")
    monkeypatch.setattr(cli, "DEFAULT_STACK", "demo")
    return root


def run_hook(script: Path, payload, env=None, timeout=30):
    """payload 為 dict/list 時轉成 JSON；為 str 時原樣送入（測 malformed input）。"""
    data = payload if isinstance(payload, str) else json.dumps(payload)
    return subprocess.run(
        [sys.executable, "-X", "utf8", str(script)],
        input=data,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=timeout,
        check=False,
    )
