"""重新產生 claude_md_python_fastapi.golden.md（只在刻意修改模板後執行）。"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

from claude_starter import cli  # noqa: E402

base = (REPO / "core" / "CLAUDE.base.md").read_text(encoding="utf-8")
stack = (REPO / "stacks" / "python-fastapi" / "CLAUDE.stack.md").read_text(encoding="utf-8")
out = Path(__file__).with_name("claude_md_python_fastapi.golden.md")
out.write_text(cli.merge_claude_md(base, stack), encoding="utf-8")
print(f"wrote {out.relative_to(REPO)}")
