"""scripts/install_user.py：合併全域 settings、備份、workspace 部署、漂移檢查。全部在 tmp 目錄執行。"""

import importlib.util
import json

import pytest
from conftest import REPO, write

spec = importlib.util.spec_from_file_location("install_user", REPO / "scripts" / "install_user.py")
iu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(iu)

PY = "C:/Python313/python.exe"
EXISTING = {
    "permissions": {"defaultMode": "auto", "deny": ["Read(./mine)"]},
    "model": "claude-opus-5-5",
    "theme": "dark",
    "statusLine": {"type": "command", "command": "status.cmd"},
    "hooks": {
        "PreToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": "orca.exe"}]}],
        "Stop": [{"hooks": [{"type": "command", "command": "orca.exe"}]}],
    },
}


@pytest.fixture(autouse=True)
def fake_python_exists(monkeypatch):
    """測試資料的 Windows 路徑在任何機器上都不存在；只把它們當成存在，其他路徑照實檢查。"""
    real = iu.interpreter_exists
    fake = {PY, "D:/py/python.exe"}
    monkeypatch.setattr(iu, "interpreter_exists", lambda p: p in fake or real(p))


@pytest.fixture
def home(tmp_path):
    h = tmp_path / ".claude"
    write(h / "settings.json", json.dumps(EXISTING))
    write(h / "CLAUDE.md", "舊的全域設定\n")
    return h


def run(home, *args):
    return iu.main(["install", "--yes", "--claude-home", str(home), "--python", PY, *args])


def settings(home):
    return json.loads((home / "settings.json").read_text(encoding="utf-8"))


def test_install_merges_and_keeps_existing(home):
    assert run(home) == 0
    s = settings(home)
    for key in ("model", "theme", "statusLine"):
        assert s[key] == EXISTING[key]
    assert s["permissions"]["defaultMode"] == "auto"
    assert "Read(./mine)" in s["permissions"]["deny"]
    assert "Read(~/.ssh/**)" in s["permissions"]["deny"]
    assert s["hooks"]["Stop"] == EXISTING["hooks"]["Stop"]
    pre = s["hooks"]["PreToolUse"]
    assert pre[0]["hooks"][0]["command"] == "orca.exe"
    guard = pre[1]["hooks"][0]["command"]
    assert guard == f'"{PY}" -X utf8 "{iu.posix(home)}/hooks/guard_secrets.py"'
    assert "{{" not in json.dumps(s)
    assert "SessionStart" in s["hooks"]


def test_install_copies_files_and_backs_up(home):
    run(home)
    assert (home / "CLAUDE.md").read_text(encoding="utf-8") == (
        REPO / "user" / "CLAUDE.md"
    ).read_text(encoding="utf-8")
    assert (home / "hooks" / "guard_secrets.py").is_file()
    assert (home / "hooks" / "check_env.py").is_file()
    backups = list(home.glob("backup-*"))
    assert len(backups) == 1
    assert (backups[0] / "CLAUDE.md").read_text(encoding="utf-8") == "舊的全域設定\n"
    assert json.loads((backups[0] / "settings.json").read_text(encoding="utf-8")) == EXISTING


def test_install_idempotent(home):
    run(home)
    first = settings(home)
    assert iu.planned_changes(PY, home) == []
    run(home)
    assert settings(home) == first
    assert len(settings(home)["hooks"]["PreToolUse"]) == 2


def test_python_change_replaces_managed_hook(home):
    run(home)
    iu.main(["install", "--yes", "--claude-home", str(home), "--python", "D:/py/python.exe"])
    pre = settings(home)["hooks"]["PreToolUse"]
    assert len(pre) == 2
    assert "D:/py/python.exe" in pre[1]["hooks"][0]["command"]


def test_diff_does_not_write(home, capsys):
    before = (home / "settings.json").read_text(encoding="utf-8")
    assert iu.main(["diff", "--claude-home", str(home), "--python", PY]) == 1
    assert (home / "settings.json").read_text(encoding="utf-8") == before
    assert not (home / "hooks").exists()
    assert "guard_secrets.py" in capsys.readouterr().out


def test_without_yes_declined_writes_nothing(home, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _: "n")
    assert iu.main(["install", "--claude-home", str(home), "--python", PY]) == 0
    assert json.loads((home / "settings.json").read_text(encoding="utf-8")) == EXISTING


def test_fresh_home(tmp_path):
    h = tmp_path / "new-home"
    assert run(h) == 0
    assert settings(h)["permissions"]["deny"][0] == "Read(~/.ssh/**)"


@pytest.fixture
def fake_workspace_src(tmp_path, monkeypatch):
    """user/workspace/ 不進 git；測試用 tmp 裡的假正本。"""
    src = tmp_path / "workspace-src"
    write(src / "00_Projects" / "02_Work" / "CLAUDE.md", "# Work\n")
    write(
        src / "02_Data" / ".claude" / "settings.json",
        json.dumps(
            {
                "hooks": {
                    "PreToolUse": [
                        {
                            "matcher": "Read",
                            "hooks": [
                                {
                                    "type": "command",
                                    "command": '"{{PYTHON}}" -X utf8 '
                                    '"{{CLAUDE_HOME}}/hooks/guard_secrets.py" --deny-dir sensitive',
                                }
                            ],
                        }
                    ]
                }
            }
        ),
    )
    for sub in ("raw", "processed", "outputs", "scripts", "sensitive"):
        write(src / "02_Data" / sub / ".gitkeep", "")
    monkeypatch.setattr(iu, "WORKSPACE_SRC", src)
    return src


def test_workspace_deploy_and_drift(home, tmp_path, fake_workspace_src):
    ws = tmp_path / "ws"
    ws.mkdir()
    assert iu.drift(home) is None
    assert run(home, "--workspace", str(ws)) == 0
    data = json.loads((ws / "02_Data" / ".claude" / "settings.json").read_text(encoding="utf-8"))
    cmd = data["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
    assert cmd.startswith(f'"{PY}"') and "--deny-dir sensitive" in cmd
    for sub in ("raw", "processed", "outputs", "scripts", "sensitive"):
        assert (ws / "02_Data" / sub).is_dir(), sub
    assert not list(ws.rglob(".gitkeep"))
    assert (ws / "00_Projects" / "02_Work" / "CLAUDE.md").is_file()
    assert iu.drift(home) == []
    write(ws / "00_Projects" / "02_Work" / "CLAUDE.md", "被手改\n")
    assert iu.drift(home) == [iu.posix(ws / "00_Projects" / "02_Work" / "CLAUDE.md")]


def test_relative_workspace_backup_keeps_full_path(home, tmp_path, fake_workspace_src, monkeypatch):
    monkeypatch.chdir(tmp_path)
    target = tmp_path / "ws" / "00_Projects" / "02_Work" / "CLAUDE.md"
    write(target, "舊內容\n")
    assert run(home, "--workspace", "ws") == 0
    backup = next(home.glob("backup-*"))
    full = target.resolve()
    saved = backup / "workspace" / full.relative_to(full.anchor)
    assert saved.read_text(encoding="utf-8") == "舊內容\n"


def test_missing_workspace_source(home, tmp_path, monkeypatch):
    monkeypatch.setattr(iu, "WORKSPACE_SRC", tmp_path / "none")
    (tmp_path / "ws").mkdir()
    assert run(home, "--workspace", str(tmp_path / "ws")) == 1


def test_missing_workspace(home, tmp_path, fake_workspace_src):
    assert run(home, "--workspace", str(tmp_path / "nope")) == 1


# ---- 直譯器路徑（user-python-path）----


def fake_python(tmp_path, rel):
    exe = tmp_path / rel
    write(exe, "")
    return str(exe)


@pytest.mark.parametrize(
    "path",
    [
        "/home/u/.local/share/uv/python/cpython-3.12-linux/bin/python3",
        "C:\\Users\\me\\AppData\\Roaming\\uv\\python\\cpython-3.12\\python.exe",
        "/p/.venv/bin/python",
        "/p/venv/bin/python",
        "/home/u/.cache/pypoetry/virtualenvs/x/bin/python",
        "/home/u/.pyenv/versions/3.12.1/bin/python",
        "/opt/homebrew/Cellar/python@3.12/3.12.1/bin/python3.12",
    ],
)
def test_unstable_python_detected(path):
    assert iu.unstable_python_reason(path)


@pytest.mark.parametrize(
    "path",
    [
        "/usr/bin/python3",
        "/opt/homebrew/bin/python3",
        "C:/Windows/py.exe",
        "C:/Python313/python.exe",
        "/Library/Frameworks/Python.framework/Versions/3.13/bin/python3",
    ],
)
def test_stable_python_not_flagged(path):
    assert iu.unstable_python_reason(path) is None


def test_explicit_unstable_python_allowed_with_warning(home, tmp_path, capsys):
    exe = fake_python(tmp_path, "x/uv/python/cpython-3.12/bin/python3")
    assert iu.main(["install", "--yes", "--claude-home", str(home), "--python", exe]) == 0
    assert "警告" in capsys.readouterr().err
    assert iu.posix(exe) in json.dumps(settings(home))


def test_default_unstable_python_with_yes_writes_nothing(home, tmp_path, monkeypatch, capsys):
    exe = fake_python(tmp_path, "p/.venv/bin/python")
    monkeypatch.setattr(iu, "default_python", lambda: exe)
    before = sorted(p.relative_to(home).as_posix() for p in home.rglob("*"))
    assert iu.main(["install", "--yes", "--claude-home", str(home)]) == 1
    assert sorted(p.relative_to(home).as_posix() for p in home.rglob("*")) == before
    err = capsys.readouterr().err
    assert "警告" in err and "py -3" in err


def test_default_unstable_python_declined(home, tmp_path, monkeypatch):
    exe = fake_python(tmp_path, "p/.venv/bin/python")
    monkeypatch.setattr(iu, "default_python", lambda: exe)
    monkeypatch.setattr("builtins.input", lambda _: "n")
    before = (home / "settings.json").read_text(encoding="utf-8")
    assert iu.main(["install", "--claude-home", str(home)]) == 1
    assert (home / "settings.json").read_text(encoding="utf-8") == before
    assert not (home / iu.STATE_FILE).exists()


def test_default_unstable_python_diff_only_warns(home, tmp_path, monkeypatch, capsys):
    exe = fake_python(tmp_path, "p/.venv/bin/python")
    monkeypatch.setattr(iu, "default_python", lambda: exe)
    iu.main(["diff", "--claude-home", str(home)])
    assert "警告" in capsys.readouterr().err


def test_missing_python_rejected(home, tmp_path, capsys):
    before = sorted(p.relative_to(home).as_posix() for p in home.rglob("*"))
    missing = str(tmp_path / "nope" / "python3")
    assert iu.main(["install", "--yes", "--claude-home", str(home), "--python", missing]) == 1
    assert sorted(p.relative_to(home).as_posix() for p in home.rglob("*")) == before
    assert "直譯器不存在" in capsys.readouterr().err


def test_drift_reports_missing_python(home, tmp_path):
    exe = fake_python(tmp_path, "bin/python3")
    assert iu.main(["install", "--yes", "--claude-home", str(home), "--python", exe]) == 0
    assert iu.drift(home) == []
    (tmp_path / "bin" / "python3").unlink()
    changes = iu.drift(home)
    assert any(iu.posix(exe) in c and "直譯器不存在" in c for c in changes), changes
