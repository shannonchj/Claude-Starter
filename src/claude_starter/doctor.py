"""claude-starter doctor：在專案內檢查專案與這台電腦的狀態，只讀不寫。

逐項輸出 OK / WARN / FAIL；任一 FAIL 就 exit 1（可用在 CI）。預設不連網路，`--online` 才查最新版 tag。
每項檢查是回傳 (狀態, 訊息) 的函式，方便個別測試。只用標準庫。
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__, base, cli, lockfile, migrations, user

OK, WARN, FAIL = "OK", "WARN", "FAIL"
SETTINGS = ".claude/settings.json"
LOCAL_SETTINGS = ".claude/settings.local.json"
STARTER_NEW = ".starter-new"
# 走訪專案時跳過的資料夾：只限版本控制、依賴與快取（大型專案上 rglob 整棵樹會很慢）。
# dist、build 等名稱可能是受管檔案所在的資料夾（例如 docs/build），不跳過以免漏報
SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
}


def check_template_version(target: Path):
    try:
        lock = lockfile.load(target)
    except ValueError:
        return WARN, "lock 檔無法解析，無法比對版本"
    if lock is None:
        return WARN, "沒有 lock 檔，無法比對版本"
    old = lock.get("version")
    if migrations.parse_version(old) is None:
        return WARN, f"lock 版本 {old!r} 不是版本號"
    if migrations.parse_version(old) >= migrations.parse_version(__version__):
        return OK, f"{old}（已安裝的工具為 {__version__}）"
    behind = migrations.between(old, __version__)
    lines = [
        f"lock 版本 {old} 落後已安裝的工具 {__version__}（{len(behind)} 版）；執行 claude-starter update"
    ]
    lines += [f"  · {m['version']}：{m['notes']}" for m in behind if m.get("notes")]
    return WARN, "\n".join(lines)


def latest_tag(url: str):
    """用 git ls-remote 查 url 最新的 v<版本> tag；查不到回傳 None。"""
    try:
        result = subprocess.run(
            ["git", "ls-remote", "--tags", "--refs", url],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    versions = []
    for tag in re.findall(r"refs/tags/(\S+)", result.stdout):
        version = migrations.parse_version(tag)
        if version is not None:
            versions.append((version, tag.lstrip("v")))
    return max(versions)[1] if versions else None


def check_latest(online: bool, url=base.DEFAULT_URL):
    if not online:
        return OK, "未檢查（預設不連網路；加 --online 查詢最新版）"
    latest = latest_tag(url)
    if latest is None:
        return WARN, f"無法從 {url} 取得 tag"
    if migrations.parse_version(latest) > migrations.parse_version(__version__):
        return WARN, f"有新版 {latest}（已安裝 {__version__}）；執行 uv tool upgrade claude-starter"
    return OK, f"已安裝的 {__version__} 是最新版"


def check_lock(target: Path):
    try:
        lock = lockfile.load(target)
    except ValueError as exc:
        return FAIL, f"{lockfile.LOCK_PATH} 無法解析：{exc}"
    if lock is None:
        return WARN, (
            f"沒有 {lockfile.LOCK_PATH}（舊版產生的專案）；"
            "執行 claude-starter update --assume-ref auto 推測基準版"
        )
    return OK, f"{len(lock.get('files', {}))} 個檔案有紀錄"


def check_user_layer(home: Path):
    try:
        changes = user.drift(home)
    except Exception as exc:  # noqa: BLE001 本機設定損壞只警告
        return WARN, f"檢查失敗：{exc!r}"
    if changes is None:
        return WARN, f"{home} 沒有部署紀錄；執行 claude-starter user install"
    if changes:
        listed = "\n".join(f"  - {path}" for path in changes)
        return (
            WARN,
            f"{len(changes)} 項與已部署的不同；執行 claude-starter user diff 查看\n{listed}",
        )
    return OK, f"{home} 與目前版本一致"


def check_hook_python(home: Path):
    python = user.read_state(home).get("python")
    if not python:
        return OK, "沒有部署紀錄，略過"
    if not Path(python).is_file():
        return FAIL, (
            f"全域 hook 使用的 Python 不存在：{python}；"
            "執行 claude-starter user install --python <Python 絕對路徑>"
        )
    return OK, python


def _registers_guard(path: Path) -> bool:
    if not path.is_file():
        return False
    settings, problem = cli.read_settings(path)
    return not problem and isinstance(settings, dict) and cli.GUARD in cli.hook_scripts(settings)


def check_bash_guard(target: Path):
    if _registers_guard(target / SETTINGS):
        return FAIL, (
            f"{SETTINGS} 註冊了 {cli.GUARD}：/steward 的 watch 無法啟動；"
            "部署全域層後執行 claude-starter update 移除"
        )
    if cli.globally_deployed(cli.GUARD):
        return OK, "全域層已部署"
    if _registers_guard(target / LOCAL_SETTINGS):
        return WARN, f"全域層未部署；目前由 {LOCAL_SETTINGS} 註冊（/steward 的 watch 無法啟動）"
    return FAIL, "全域層未部署危險指令 guard；執行 claude-starter user install"


def check_sh():
    path = shutil.which("sh")
    if path is None:
        hint = "安裝 Git for Windows" if sys.platform == "win32" else "安裝 sh"
        return FAIL, f"找不到 sh：專案層的 hook 無法執行；{hint}"
    return OK, path


def check_sandbox_deps(platform=None):
    platform = platform or sys.platform
    if not platform.startswith("linux"):
        return OK, "不適用（非 Linux）"
    reason = user.sandbox_unavailable_reason(platform)
    return (WARN, reason) if reason else (OK, "bwrap、socat 已安裝")


def check_starter_new(target: Path):
    pending = []
    for folder, dirs, files in os.walk(target):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        rel = Path(folder).relative_to(target)
        pending += [(rel / name).as_posix() for name in files if name.endswith(STARTER_NEW)]
    pending.sort()
    if pending:
        listed = "\n".join(f"  - {rel}" for rel in pending)
        return WARN, f"{len(pending)} 個新版檔案待處理（合併後刪除）：\n{listed}"
    return OK, "沒有"


def run_checks(target: Path, home: Path, online: bool):
    return [
        ("模板版本", check_template_version(target)),
        ("最新版", check_latest(online)),
        ("lock 檔", check_lock(target)),
        ("全域層", check_user_layer(home)),
        ("全域 hook 的 Python", check_hook_python(home)),
        ("Bash guard", check_bash_guard(target)),
        ("sh", check_sh()),
        ("沙箱依賴", check_sandbox_deps()),
        ("待處理檔案", check_starter_new(target)),
    ]


def main(argv=None) -> int:
    cli.use_utf8_stdio()
    parser = argparse.ArgumentParser(
        prog="claude-starter doctor", description=__doc__.splitlines()[0]
    )
    parser.add_argument("--target", default=".", help="專案路徑（預設為目前所在資料夾）")
    parser.add_argument("--online", action="store_true", help="用 git ls-remote 查最新版 tag")
    args = parser.parse_args(argv)
    target = Path(args.target).resolve()
    if not target.is_dir():
        print(f"找不到專案資料夾：{target}", file=sys.stderr)
        return 1
    results = run_checks(target, user.claude_home(), args.online)
    for name, (status, message) in results:
        first, *rest = message.split("\n")
        print(f"[{status:<4}] {name}：{first}")
        for line in rest:
            print(f"       {line}")
    failed = sum(status == FAIL for _, (status, _) in results)
    warned = sum(status == WARN for _, (status, _) in results)
    print(f"\n{len(results)} 項檢查：{failed} FAIL、{warned} WARN")
    return 1 if failed else 0
