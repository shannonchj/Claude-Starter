"""claude-starter user：把 user/ 的全域設定（與選用的 workspace 資料夾設定）部署到本機。user/ 是唯一來源。

用法（hook 指令會寫入 Python 的絕對路徑；在 venv 中執行時改用其 base 直譯器，見 default_python）：
    claude-starter user diff [--workspace <目的地>] [--workspace-from <來源>]
    claude-starter user install [--workspace <目的地>] [--workspace-from <來源>] [--yes]
clone 後的舊用法 `py -3 scripts/install_user.py ...` 仍可用（轉呼叫本模組）。

部署內容：
    user/CLAUDE.md        → <claude_home>/CLAUDE.md
    user/hooks/*.py       → <claude_home>/hooks/
    user/settings.json    → <claude_home>/settings.json（合併，不覆寫）
    user/settings.sandbox.json → 同上（只在 macOS / Linux；--no-sandbox 略過）
    <workspace 來源>/**   → <workspace>/**（只有指定 --workspace 時；只部署資料夾結構與各資料夾的
                             CLAUDE.md、.claude/settings.json）

workspace 來源的優先順序：--workspace-from（本機路徑或 git URL）→ 從 clone 執行且 repo 的 user/workspace/
存在（依套件檔案位置判斷，不看目前所在的資料夾）→ 都沒有就不部署 workspace。

settings.json 只合併三件事：permissions.deny（聯集）、autoMode 的 environment / allow / soft_deny /
hard_deny（各自去重聯集，第一項固定為 "$defaults"），以及本工具管理的 hooks（指令含 guard_secrets.py、
block_dangerous_bash.py、check_env.py 的 entry 先移除再加入）。model、theme、statusLine、其他 hooks 等保留不動。
`{{PYTHON}}`、`{{CLAUDE_HOME}}` 在部署時換成絕對路徑（workspace 的 settings.json 也一樣）。

install 寫入前會顯示 diff，並把會被修改的檔案備份到 <claude_home>/backup-<YYYYMMDD-HHMMSS>/；
沒有 --yes 時逐一詢問；沒有終端機可以回答（非互動）又沒加 --yes 時，不修改任何既有檔案，
只建立缺少的檔案與資料夾，並列出被跳過的檔案。部署資訊記在 <claude_home>/claude-starter.json，
供 verify.py 與 doctor 檢查漂移。

<claude_home>：環境變數 CLAUDE_CONFIG_DIR，否則 ~/.claude（Windows 為 %USERPROFILE%\\.claude）。
只用標準庫。
"""

import argparse
import datetime as dt
import difflib
import json
import os
import platform as _platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import cli

# 安裝後是套件內的 templates/；從 clone 執行時是 repo 根目錄（依套件檔案位置判斷，見 cli._templates_root）
REPO = cli.ROOT
USER = REPO / "user"
STATE_FILE = "claude-starter.json"
# 從 clone 執行時的預設 workspace 來源；含個人資料夾結構，不進 git、不打包進 wheel
WORKSPACE_SRC = USER / "workspace"
# workspace 只部署這些檔案（其餘只建立資料夾結構）
WORKSPACE_FILES = ("CLAUDE.md", ".claude/settings.json")
MANAGED_SCRIPTS = ("guard_secrets.py", "block_dangerous_bash.py", "check_env.py")
AUTO_MODE_LISTS = ("environment", "allow", "soft_deny", "hard_deny")
DEFAULTS = "$defaults"
SANDBOX_FILE = USER / "settings.sandbox.json"
SANDBOX_PLATFORMS = ("darwin", "linux")


def claude_home() -> Path:
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(env).expanduser() if env else Path.home() / ".claude"


def default_python() -> str:
    """不在 venv 中就用目前直譯器；在 venv 中改用其 base，避免 hook 依賴可被刪除的 .venv。"""
    if sys.prefix != sys.base_prefix:
        return getattr(sys, "_base_executable", sys.executable)
    return sys.executable


def posix(path) -> str:
    return str(path).replace("\\", "/")


def render(text: str, python: str, home: Path) -> str:
    return text.replace("{{PYTHON}}", posix(python)).replace("{{CLAUDE_HOME}}", posix(home))


def _is_managed(entry) -> bool:
    return any(
        script in h.get("command", "") for h in entry.get("hooks", []) for script in MANAGED_SCRIPTS
    )


def merge_auto_mode(result: dict, managed: dict):
    """autoMode 的四個清單各自取去重聯集（既有項目在前），並確保第一項是 "$defaults"。

    少了 "$defaults" 會取代 Anthropic 的內建規則，所以既有清單缺少時也補上。其他 autoMode 鍵保留既有值。
    """
    if not managed:
        return
    auto = result.get("autoMode")
    if not isinstance(auto, dict):
        auto = result["autoMode"] = {}
    for key in AUTO_MODE_LISTS:
        current = auto.get(key) if isinstance(auto.get(key), list) else []
        merged = [DEFAULTS]
        for item in current + list(managed.get(key, [])):
            if item not in merged:
                merged.append(item)
        auto[key] = merged
    for key, value in managed.items():
        if key not in AUTO_MODE_LISTS:
            auto.setdefault(key, value)


SANDBOX_LINUX_TOOLS = ("bwrap", "socat")


def sandbox_unavailable_reason(platform=None):
    """沙箱無法使用的原因；可以使用時回傳 None。

    failIfUnavailable 會讓不支援的環境連 Claude Code 都啟動不了（SessionStart 的 check_env.py 也不會執行），
    所以在部署前就檢查：原生 Windows、WSL1、Linux 缺少 bubblewrap / socat 都不寫入。
    """
    platform = platform or sys.platform
    if not platform.startswith(SANDBOX_PLATFORMS):
        return "原生 Windows 無沙箱；需要隔離時建議改用 WSL2"
    if platform.startswith("linux"):
        release = _platform.release().lower()
        if "microsoft" in release and "wsl2" not in release:
            return "WSL1 不支援沙箱；請改用 WSL2"
        missing = [tool for tool in SANDBOX_LINUX_TOOLS if shutil.which(tool) is None]
        if missing:
            return (
                f"找不到 {'、'.join(missing)}，沙箱無法啟用"
                "（Debian / Ubuntu：sudo apt-get install bubblewrap socat），安裝後重新執行 install"
            )
    return None


def sandbox_supported(platform=None) -> bool:
    """macOS 用 Seatbelt；Linux / WSL2 用 bubblewrap（需 bwrap 與 socat）；原生 Windows、WSL1 沒有沙箱。"""
    return sandbox_unavailable_reason(platform) is None


def _merge_deep(current: dict, managed: dict):
    """純量以 managed 為準；清單取聯集（既有項目在前）；dict 遞迴；current 其他鍵保留。"""
    for key, value in managed.items():
        if isinstance(value, dict):
            if not isinstance(current.get(key), dict):
                current[key] = {}
            _merge_deep(current[key], value)
        elif isinstance(value, list):
            existing = current.get(key) if isinstance(current.get(key), list) else []
            current[key] = existing + [v for v in value if v not in existing]
        else:
            current[key] = value


def merge_sandbox(result: dict, managed: dict):
    if managed:
        _merge_deep(result, {"sandbox": managed})


def sandbox_dirs(managed: dict):
    """沙箱 allowWrite 中位於家目錄的資料夾；Linux / WSL2 上資料夾不存在時寫入會失敗，需先建立。"""
    paths = (managed.get("filesystem") or {}).get("allowWrite") or []
    return [Path(p).expanduser() for p in paths if p.startswith("~/")]


def merge_user_settings(current: dict, managed: dict) -> dict:
    """把 managed（已 render 的 user/settings.json）合併進 current；不動其他鍵。"""
    result = json.loads(json.dumps(current))
    deny = result.setdefault("permissions", {}).setdefault("deny", [])
    deny.extend(r for r in managed.get("permissions", {}).get("deny", []) if r not in deny)
    merge_auto_mode(result, managed.get("autoMode") or {})
    hooks = result.setdefault("hooks", {})
    for event, entries in managed.get("hooks", {}).items():
        kept = [e for e in hooks.get(event, []) if not _is_managed(e)]
        hooks[event] = kept + json.loads(json.dumps(entries))
    merge_sandbox(result, managed.get("sandbox") or {})
    return result


def _dump(data: dict) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def _read(path: Path):
    return path.read_text(encoding="utf-8") if path.is_file() else None


def load_sandbox() -> dict:
    return json.loads(SANDBOX_FILE.read_text(encoding="utf-8")).get("sandbox") or {}


def workspace_items(src_root: Path):
    """workspace 來源中要部署的項目：(相對路徑, 是否為檔案)。資料夾全部建立；檔案只取 WORKSPACE_FILES。"""
    items = []
    for src in sorted(src_root.rglob("*")):
        rel = src.relative_to(src_root)
        if ".git" in rel.parts:
            continue
        if src.is_dir():
            items.append((rel, False))
        elif any(
            rel.as_posix() == name or rel.as_posix().endswith("/" + name)
            for name in WORKSPACE_FILES
        ):
            items.append((rel, True))
    return items


def planned_changes(python: str, home: Path, workspace=None, sandbox=False, workspace_src=None):
    """回傳 [(目標路徑, 新內容 str 或 None 表示建立資料夾, 舊內容 str 或 None)]，只含有差異者。"""
    changes = []

    def add(target: Path, new: str):
        old = _read(target)
        if old != new:
            changes.append((target, new, old))

    add(home / "CLAUDE.md", (USER / "CLAUDE.md").read_text(encoding="utf-8"))
    for hook in sorted((USER / "hooks").glob("*.py")):
        add(home / "hooks" / hook.name, hook.read_text(encoding="utf-8"))

    managed = json.loads(render((USER / "settings.json").read_text(encoding="utf-8"), python, home))
    managed.pop("_comment", None)
    if sandbox:
        managed["sandbox"] = load_sandbox()
        for folder in sandbox_dirs(managed["sandbox"]):
            if not folder.is_dir():
                changes.append((folder, None, None))
    current_text = _read(home / "settings.json")
    current = json.loads(current_text) if current_text else {}
    merged = merge_user_settings(current, managed)
    if merged != current:
        changes.append((home / "settings.json", _dump(merged), current_text))

    if workspace is not None and workspace_src is not None:
        src_root = Path(workspace_src)
        for rel, is_file in workspace_items(src_root):
            target = Path(workspace) / rel
            if not is_file:
                if not target.is_dir():
                    changes.append((target, None, None))
                continue
            add(target, render((src_root / rel).read_text(encoding="utf-8"), python, home))
    return changes


def show_diff(target: Path, new, old):
    if new is None:
        print(f"== 建立資料夾：{target}")
        return
    label = "新增" if old is None else "修改"
    print(f"== {label}：{target}")
    diff = difflib.unified_diff(
        (old or "").splitlines(keepends=True),
        new.splitlines(keepends=True),
        fromfile="現有",
        tofile="部署後",
    )
    sys.stdout.writelines(diff)
    print()


def interactive() -> bool:
    try:
        return sys.stdin is not None and sys.stdin.isatty()
    except (AttributeError, ValueError):
        return False


def confirm(question: str) -> bool:
    try:
        return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def install(changes, home: Path, assume_yes: bool, stamp: str, can_ask=None):
    """回傳 (已寫入, 備份資料夾, 因非互動而跳過的檔案)。

    沒有 --yes：可以詢問時逐一詢問；不能詢問（非互動）時不修改任何既有檔案，只建立缺少的檔案與資料夾。
    """
    backup = home / f"backup-{stamp}"
    can_ask = interactive() if can_ask is None else can_ask
    written, skipped = [], []
    for target, new, old in changes:
        show_diff(target, new, old)
        if not assume_yes:
            if not can_ask:
                if old is not None:
                    print("  略過（非互動且沒有 --yes，不修改既有檔案）")
                    skipped.append(target)
                    continue
            elif not confirm(f"套用到 {target}？"):
                print("  略過")
                continue
        if new is None:
            target.mkdir(parents=True, exist_ok=True)
            written.append(target)
            continue
        if old is not None:
            # 家目錄內的檔案保留相對路徑；其他位置（workspace）以完整路徑去掉磁碟代號存放
            try:
                rel = target.relative_to(home)
            except ValueError:
                # 先 resolve：相對路徑的第一段是真實資料夾名稱，不是磁碟代號
                full = target.resolve()
                rel = Path("workspace") / full.relative_to(full.anchor)
            dest = backup / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, dest)
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "w", encoding="utf-8", newline="\n") as f:
            f.write(new)
        written.append(target)
    return written, backup, skipped


def write_state(
    home: Path, python: str, workspace, sandbox=False, workspace_src=None, workspace_src_label=None
):
    path = home / STATE_FILE
    state = json.loads(_read(path) or "{}")
    state.update({"repo": posix(REPO), "python": posix(python), "sandbox": sandbox})
    if workspace is not None and workspace_src is not None:
        state["workspace"] = posix(Path(workspace).resolve())
        state["workspace_source"] = workspace_src_label or posix(Path(workspace_src).resolve())
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(_dump(state))


def read_state(home: Path) -> dict:
    text = _read(home / STATE_FILE)
    return json.loads(text) if text else {}


def drift(home=None):
    """verify.py 用：回傳與已部署版本的差異清單；沒有部署過（無 claude_home 或無 state）回傳 None。"""
    home = home or claude_home()
    state = read_state(home)
    if not home.is_dir() or not state:
        return None
    workspace = state.get("workspace")
    source = state.get("workspace_source")
    if source is None and workspace:
        source = posix(WORKSPACE_SRC)  # 舊版紀錄：當時固定從 repo 的 user/workspace/ 部署
    # 只重新比對本機資料夾來源；git URL 來源要 clone，不在漂移檢查中進行
    if not (workspace and Path(workspace).is_dir() and source and Path(source).is_dir()):
        workspace = source = None
    sandbox = state.get("sandbox", sandbox_supported())
    python = state.get("python", default_python())
    changes = planned_changes(python, home, workspace, sandbox, source)
    return [posix(t) for t, _, _ in changes]


def use_utf8_stdio():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


GIT_URL = re.compile(r"^(?:[a-z][a-z0-9+.-]*://|[\w.-]+@[\w.-]+:)", re.IGNORECASE)


def default_workspace_source():
    """從 clone 執行（模板根目錄不是套件內的 templates/）且 repo 有 user/workspace/ 時回傳它。"""
    if cli.PACKAGED or not WORKSPACE_SRC.is_dir():
        return None
    return WORKSPACE_SRC


def clone_workspace(url: str, into: Path) -> Path:
    dst = into / "workspace-source"
    try:
        result = subprocess.run(
            ["git", "clone", "--quiet", "--depth", "1", url, str(dst)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SystemExit(f"無法 clone workspace 來源 {url}：{exc}") from exc
    if result.returncode != 0:
        raise SystemExit(f"無法 clone workspace 來源 {url}：{result.stderr.strip()}")
    return dst


def main(argv=None) -> int:
    use_utf8_stdio()
    parser = argparse.ArgumentParser(
        prog="claude-starter user", description=__doc__.splitlines()[0]
    )
    parser.add_argument("action", choices=["diff", "install"])
    parser.add_argument("--workspace", help="workspace 部署的目的地資料夾")
    parser.add_argument(
        "--workspace-from",
        help="workspace 來源：本機資料夾或 git URL（例如私有 repo）；省略時從 clone 執行才用 repo 的 user/workspace/",
    )
    parser.add_argument("--claude-home", help="預設 CLAUDE_CONFIG_DIR 或 ~/.claude")
    parser.add_argument(
        "--python",
        help="hook 使用的 Python 絕對路徑（預設為執行本指令的直譯器；在 venv 中用其 base）",
    )
    parser.add_argument("--yes", action="store_true", help="不逐一詢問（仍會顯示 diff 並備份）")
    parser.add_argument(
        "--no-sandbox", action="store_true", help="不合併 settings.sandbox.json（OS 沙箱設定）"
    )
    args = parser.parse_args(argv)

    home = Path(args.claude_home).expanduser() if args.claude_home else claude_home()
    state = read_state(home)
    python = args.python or state.get("python") or default_python()
    workspace = args.workspace
    if workspace is not None and not Path(workspace).is_dir():
        print(f"找不到 workspace 資料夾：{workspace}", file=sys.stderr)
        return 1
    if args.workspace_from and workspace is None:
        print("--workspace-from 需要搭配 --workspace <目的地>", file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory(prefix="claude-starter-ws-") as tmp:
        workspace_src, label = None, None
        if workspace is not None:
            if args.workspace_from:
                source = args.workspace_from
                if Path(source).expanduser().is_dir():
                    workspace_src = Path(source).expanduser().resolve()
                elif GIT_URL.match(source):
                    try:
                        workspace_src = clone_workspace(source, Path(tmp))
                    except SystemExit as exc:
                        print(exc, file=sys.stderr)
                        return 1
                    label = source
                else:
                    print(f"找不到 workspace 來源：{source}", file=sys.stderr)
                    return 1
            else:
                workspace_src = default_workspace_source()
                if workspace_src is None:
                    print("未指定 workspace 來源，沒有部署任何檔案（用 --workspace-from 指定）")
                    workspace = None
                else:
                    print(f"使用 {workspace_src} 作為 workspace 來源")

        reason = None if args.no_sandbox else sandbox_unavailable_reason()
        sandbox = not args.no_sandbox and reason is None
        print(f"claude_home：{home}\nPython：{posix(python)}")
        if reason:
            print(f"略過 settings.sandbox.json：{reason}")
        if workspace:
            print(f"workspace：{Path(workspace).resolve()}")
        changes = planned_changes(python, home, workspace, sandbox, workspace_src)
        if not changes:
            print("沒有差異。")
            if args.action == "install":
                write_state(home, python, workspace, sandbox, workspace_src, label)
            return 0

        if args.action == "diff":
            for change in changes:
                show_diff(*change)
            print(f"共 {len(changes)} 項差異；執行 install 套用。")
            return 1

        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        written, backup, skipped = install(changes, home, args.yes, stamp)
        if written:
            write_state(home, python, workspace, sandbox, workspace_src, label)
        print(f"\n已寫入 {len(written)} 項。")
        if backup.is_dir():
            print(f"備份：{backup}")
        if skipped:
            print(
                f"非互動且沒有 --yes，跳過 {len(skipped)} 個內容不同的既有檔案（確認後加 --yes 重跑）："
            )
            print("\n".join(f"  - {target}" for target in skipped))
        return 0
