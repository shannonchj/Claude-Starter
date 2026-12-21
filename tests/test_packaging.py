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
