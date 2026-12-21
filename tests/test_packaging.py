import re

from conftest import REPO


def test_pytest_not_runtime_dependency():
    text = (REPO / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(r"^dependencies = \[\]$", text, re.MULTILINE)
    dev = re.search(r"^\[dependency-groups\]\ndev = \[(.*?)\]", text, re.MULTILINE)
    assert dev and "pytest" in dev.group(1)


def test_requires_python_at_least_39():
    text = (REPO / "pyproject.toml").read_text(encoding="utf-8")
    assert 'requires-python = ">=3.9"' in text


def test_dev_tools():
    text = (REPO / "pyproject.toml").read_text(encoding="utf-8")
    dev = re.search(r"^\[dependency-groups\]\ndev = \[(.*?)\]", text, re.MULTILINE).group(1)
    assert "pytest" in dev and "ruff" in dev
    assert re.search(r"^dependencies = \[\]$", text, re.MULTILINE)


def test_bash_guard_packaged_for_with_bash_guard():
    """--with-bash-guard 從 templates/user/hooks/ 複製；wheel 只帶 guard，不帶 user/ 其他內容。"""
    text = (REPO / "pyproject.toml").read_text(encoding="utf-8")
    assert (
        '"user/hooks/block_dangerous_bash.py" = '
        '"claude_starter/templates/user/hooks/block_dangerous_bash.py"' in text
    )
    assert not re.search(r'^"user/?"\s*=', text, re.MULTILINE)
    assert (REPO / "user" / "hooks" / "block_dangerous_bash.py").is_file()


def test_user_layer_packaged_without_workspace():
    """claude-starter user install 不必 clone：user/ 的設定與每個 hook 都打包；user/workspace/ 不打包。"""
    text = (REPO / "pyproject.toml").read_text(encoding="utf-8")
    sources = re.findall(r'^"(user/[^"]+)" = "claude_starter/templates/\1"$', text, re.MULTILINE)
    expected = {"user/CLAUDE.md", "user/settings.json", "user/settings.sandbox.json"}
    expected |= {f"user/hooks/{p.name}" for p in (REPO / "user" / "hooks").glob("*.py")}
    assert set(sources) == expected
    section = text.split("[tool.hatch.build.targets.wheel.force-include]")[1].split("\n[", 1)[0]
    entries = [line for line in section.splitlines() if line.startswith('"')]
    assert not [line for line in entries if "user/workspace" in line or line.startswith('"user" ')]


def test_main_module_exists():
    assert (REPO / "src" / "claude_starter" / "__main__.py").is_file()
