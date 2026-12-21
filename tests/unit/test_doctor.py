"""claude-starter doctor：每項檢查至少一個 OK 與一個非 OK 案例；只讀不寫；預設不連網路。全部在 tmp。"""

import json
import sys

import pytest
from conftest import cli, write

from claude_starter import __version__, doctor, lockfile, migrations, user

OK, WARN, FAIL = doctor.OK, doctor.WARN, doctor.FAIL
GUARD_CMD = '"py" -X utf8 "{home}/hooks/block_dangerous_bash.py"'
# 專案層註冊 guard 的實際格式（--with-bash-guard 寫入 settings.local.json 的同一條指令）
PROJECT_GUARD_CMD = cli.BASH_GUARD_LOCAL["hooks"]["PreToolUse"][0]["hooks"][0]["command"]


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    home = tmp_path / "claude-home"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home))
    monkeypatch.setenv("HOME", str(tmp_path / "user-home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "user-home"))
    monkeypatch.setenv("CLAUDE_STARTER_SOURCE_COMMIT", "a" * 40)

    def no_network(*args, **kwargs):
        raise AssertionError(f"不應該執行外部指令：{args}")

    monkeypatch.setattr(doctor.subprocess, "run", no_network)
    return home


def _guard_settings(path, command):
    hook = {"type": "command", "command": command}
    write(path, json.dumps({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [hook]}]}}))


@pytest.fixture
def project(fake_templates, tmp_path):
    target = tmp_path / "proj"
    assert cli.main(["--target", str(target)]) == 0
    return target


def _set_lock_version(target, version):
    path = target / lockfile.LOCK_PATH
    data = json.loads(path.read_text(encoding="utf-8"))
    data["version"] = version
    write(path, json.dumps(data))


# ---- 模板版本 ----


def test_template_version_current(project):
    assert doctor.check_template_version(project)[0] == OK


def test_template_version_behind_lists_notes(project, tmp_path, monkeypatch):
    folder = tmp_path / "migrations"
    folder.mkdir()
    for version, note in (("0.1.5", "中間版"), (__version__, "最新說明")):
        data = {"version": version, "notes": note}
        (folder / f"{version}.json").write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    monkeypatch.setattr(migrations, "HERE", folder)
    _set_lock_version(project, "0.1.0")
    status, message = doctor.check_template_version(project)
    assert status == WARN
    assert "落後" in message and "（2 版）" in message
    assert "0.1.5：中間版" in message and f"{__version__}：最新說明" in message


def test_template_version_without_lock(tmp_path):
    assert doctor.check_template_version(tmp_path)[0] == WARN


# ---- 最新版 ----


def test_latest_offline_by_default():
    status, message = doctor.check_latest(online=False)
    assert status == OK and "--online" in message


@pytest.mark.parametrize(
    ("tags", "expected"),
    [(["v0.1.0", "v99.0.0", "junk"], WARN), ([f"v{__version__}", "v0.1.0"], OK), ([], WARN)],
)
def test_latest_online(monkeypatch, tags, expected):
    class Result:
        returncode = 0
        stdout = "".join(f"{'0' * 40}\trefs/tags/{tag}\n" for tag in tags)

    monkeypatch.setattr(doctor.subprocess, "run", lambda *a, **k: Result())
    assert doctor.check_latest(online=True, url="file:///x")[0] == expected


# ---- lock 檔 ----


def test_lock_ok(project):
    assert doctor.check_lock(project)[0] == OK


def test_lock_missing(tmp_path):
    status, message = doctor.check_lock(tmp_path)
    assert status == WARN and "--assume-ref auto" in message


def test_lock_invalid(tmp_path):
    write(tmp_path / lockfile.LOCK_PATH, "{壞掉")
    assert doctor.check_lock(tmp_path)[0] == FAIL


# ---- 全域層與 hook 的 Python ----


@pytest.fixture
def deployed(isolated, monkeypatch):
    monkeypatch.setattr(user, "sandbox_unavailable_reason", lambda platform=None: "測試略過")
    args = ["install", "--yes", "--claude-home", str(isolated), "--python", sys.executable]
    assert user.main(args) == 0
    return isolated


def test_user_layer_ok_and_drift(deployed):
    assert doctor.check_user_layer(deployed)[0] == OK
    write(deployed / "CLAUDE.md", "被手改\n")
    status, message = doctor.check_user_layer(deployed)
    assert status == WARN and "CLAUDE.md" in message


def test_user_layer_not_deployed(isolated):
    assert doctor.check_user_layer(isolated)[0] == WARN


def test_hook_python(deployed, tmp_path):
    assert doctor.check_hook_python(deployed)[0] == OK
    state = json.loads((deployed / user.STATE_FILE).read_text(encoding="utf-8"))
    state["python"] = str(tmp_path / "gone" / "python.exe")
    write(deployed / user.STATE_FILE, json.dumps(state))
    assert doctor.check_hook_python(deployed)[0] == FAIL


def test_hook_python_without_state(isolated):
    assert doctor.check_hook_python(isolated)[0] == OK


# ---- Bash guard ----


def test_bash_guard_global(project, isolated):
    _guard_settings(isolated / "settings.json", GUARD_CMD.format(home=isolated.as_posix()))
    assert doctor.check_bash_guard(project)[0] == OK


def test_bash_guard_missing(project):
    status, message = doctor.check_bash_guard(project)
    assert status == FAIL and "claude-starter user install" in message


def test_bash_guard_in_shared_project_settings(project, isolated):
    _guard_settings(isolated / "settings.json", GUARD_CMD.format(home=isolated.as_posix()))
    command = PROJECT_GUARD_CMD
    _guard_settings(project / ".claude" / "settings.json", command)
    status, message = doctor.check_bash_guard(project)
    assert status == FAIL and "/steward" in message


def test_bash_guard_local_only(project):
    command = PROJECT_GUARD_CMD
    _guard_settings(project / ".claude" / "settings.local.json", command)
    assert doctor.check_bash_guard(project)[0] == WARN


# ---- sh、沙箱、待處理檔案 ----


def test_sh(monkeypatch):
    monkeypatch.setattr(doctor.shutil, "which", lambda name: "/bin/sh")
    assert doctor.check_sh()[0] == OK
    monkeypatch.setattr(doctor.shutil, "which", lambda name: None)
    assert doctor.check_sh()[0] == FAIL


def test_sandbox_deps(monkeypatch):
    assert doctor.check_sandbox_deps("win32")[0] == OK
    monkeypatch.setattr(user, "sandbox_unavailable_reason", lambda platform=None: None)
    assert doctor.check_sandbox_deps("linux")[0] == OK
    monkeypatch.setattr(user, "sandbox_unavailable_reason", lambda platform=None: "找不到 bwrap")
    assert doctor.check_sandbox_deps("linux") == (WARN, "找不到 bwrap")


def test_starter_new(project):
    assert doctor.check_starter_new(project)[0] == OK
    write(project / "docs" / "README.md.starter-new", "新版\n")
    write(project / ".git" / "x.starter-new", "")
    write(project / "node_modules" / "pkg" / "y.starter-new", "")
    write(project / "docs" / "build" / "z.md.starter-new", "")
    status, message = doctor.check_starter_new(project)
    assert status == WARN and "docs/README.md.starter-new" in message and ".git" not in message
    assert "node_modules" not in message and "2 個" in message
    assert "docs/build/z.md.starter-new" in message


# ---- main ----


def _snapshot(root):
    return {p: p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_main_read_only_and_exit(project, deployed, monkeypatch, capsys):
    _guard_settings(deployed / "settings.json", GUARD_CMD.format(home=deployed.as_posix()))
    monkeypatch.setattr(doctor.shutil, "which", lambda name: "/bin/sh")
    before = _snapshot(project.parent)
    assert cli.main(["doctor", "--target", str(project)]) == 0
    assert _snapshot(project.parent) == before
    out = capsys.readouterr().out
    assert "[OK  ] Bash guard" in out and "0 FAIL" in out
    monkeypatch.setattr(doctor.shutil, "which", lambda name: None)
    assert cli.main(["doctor", "--target", str(project)]) == 1
    assert "[FAIL] sh" in capsys.readouterr().out
