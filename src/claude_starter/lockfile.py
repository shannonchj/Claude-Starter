"""`.claude/claude-starter.lock.json`：記錄套用的模板版本、來源 commit 與每個模板檔寫入當下的 hash。

之後比對磁碟上的 hash，就能分辨檔案是否被使用者改過（`claude-starter update` 的前提）。

- hash 前把 CRLF 正規化成 LF，避免 Windows `core.autocrlf` 讓所有檔案看起來都被改過
- origin：
  - template：由模板寫入，或產生時已存在且內容與模板相同；`sha256` 是當時的內容
  - preexisting：產生時已存在、內容與模板不同而被略過；沒有 hash，之後永遠不碰
  - unknown：沒有 lock 的舊 claude-starter 專案重跑時，已存在且內容與目前模板不同的檔案；
    無法判斷是使用者修改還是舊版模板，留給 update 的 `--assume-ref` 反推
- settings.json、.gitignore 走「只增不減」的合併，不記 hash，只在 `managed` 記模板加入的規則與 hook
- settings.local.json、CLAUDE.local.md 不列入
只用標準庫。
"""

import hashlib
import json
import os
import subprocess
from functools import lru_cache
from pathlib import Path

LOCK_PATH = ".claude/claude-starter.lock.json"
SCHEMA = 1
DIST_NAME = "claude-starter"
GIT_TIMEOUT = 10
# 產生結果只取決於這些路徑（相對於 repo 根目錄）
TEMPLATE_DIRS = ("core", "stacks", "user/hooks", "src/claude_starter")
TEMPLATE, PREEXISTING, UNKNOWN = "template", "preexisting", "unknown"
# classify() 的結果
UNMANAGED, MISSING, UNMODIFIED, MODIFIED = "unmanaged", "missing", "unmodified", "modified"


def normalize(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def hash_bytes(data: bytes) -> str:
    return hashlib.sha256(normalize(data)).hexdigest()


def hash_text(text: str) -> str:
    return hash_bytes(text.encode("utf-8"))


def hash_file(path: Path) -> str:
    return hash_bytes(Path(path).read_bytes())


def load(target: Path):
    """讀取 lock；不存在回傳 None。內容無法解析時拋出 ValueError（不要默默當成沒有 lock）。"""
    path = Path(target) / LOCK_PATH
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise ValueError(f"{LOCK_PATH} 無法解析：{exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
        raise ValueError(f"{LOCK_PATH} 格式不符（缺少 files）")  # noqa: TRY004 呼叫端統一處理 ValueError
    return data


def dumps(data: dict) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def save(target: Path, data: dict) -> bool:
    """寫入 lock（LF 換行）；內容與現有檔案相同就不寫，回傳是否寫入。"""
    path = Path(target) / LOCK_PATH
    text = dumps(data)
    if path.exists() and normalize(path.read_bytes()) == text.encode("utf-8"):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return True


def is_local(rel: str) -> bool:
    """個人檔（settings.local.json、CLAUDE.local.md 這類 *.local.json / *.local.md）：永遠不管理。

    `settings.local.json.example` 是模板檔，不算。
    """
    return Path(rel).name.endswith((".local.json", ".local.md"))


def classify(lock: dict, target: Path, rel: str) -> str:
    """依 lock 判斷 rel 目前的狀態：unmanaged（不在 lock、preexisting、unknown 或個人檔）、
    missing（lock 有、磁碟沒有）、unmodified、modified。"""
    entry = (lock or {}).get("files", {}).get(rel)
    if not entry or entry.get("origin") != TEMPLATE or is_local(rel):
        return UNMANAGED
    path = Path(target) / rel
    if not path.is_file():
        return MISSING
    return UNMODIFIED if hash_file(path) == entry.get("sha256") else MODIFIED


class Recorder:
    """apply() 寫檔時逐一記錄，最後 build() 產生 lock 內容。

    previous：既有 lock 的 files（重跑時沿用：被略過的檔案保留原本的紀錄與 hash）。
    legacy：沒有 lock 的舊 claude-starter 專案；已存在且與模板不同的檔案記為 unknown。
    """

    def __init__(self, previous=None, legacy=False):
        self.previous = dict(previous or {})
        self.legacy = legacy
        self.files = {}

    def written(self, rel: str, path: Path, sections=None):
        entry = {"origin": TEMPLATE, "sha256": hash_file(path)}
        if sections is not None:
            entry["merge"] = "sections"
            entry["sections"] = sections
        self.files[rel] = entry

    def skipped(self, rel: str, path: Path, template: bytes, sections=None):
        """rel 已存在而未寫入；template 是這次模板會寫入的內容。"""
        if rel in self.previous:
            self.files[rel] = self.previous[rel]
        elif hash_file(path) == hash_bytes(template):
            self.written(rel, path, sections)
        else:
            self.files[rel] = {"origin": UNKNOWN if self.legacy else PREEXISTING}

    def build(self, version: str, source: dict, stack: str, options, managed: dict) -> dict:
        files = dict(self.previous)
        files.update(self.files)
        return {
            "schema": SCHEMA,
            "version": version,
            "source": source,
            "stack": stack,
            "options": sorted(set(options)),
            "files": files,
            "managed": managed,
        }


def _git(cwd: Path, *args):
    try:
        result = subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def _direct_url():
    """從 git 安裝（uv tool install git+…、uvx --from git+…）時，PEP 610 的 direct_url.json。"""
    try:
        from importlib.metadata import PackageNotFoundError, distribution
    except ImportError:  # Python < 3.8
        return None
    try:
        text = distribution(DIST_NAME).read_text("direct_url.json")
    except (PackageNotFoundError, OSError):
        return None
    try:
        data = json.loads(text) if text else None
    except ValueError:
        return None
    vcs = (data or {}).get("vcs_info") or {}
    if vcs.get("vcs") != "git" or not vcs.get("commit_id"):
        return None
    return {"url": data.get("url"), "commit": vcs["commit_id"], "dirty": False}


@lru_cache(maxsize=None)  # noqa: UP033 init.py 舊用法仍支援 Python 3.8
def _source_info(root: str, packaged: bool):
    if packaged:
        info = _direct_url()
        if info:
            return info
    elif (Path(root) / ".git").exists():
        # 只在模板根目錄本身是 git repo 時才問 git，避免抓到外層 repo（例如安裝在某專案的 .venv）
        commit = _git(Path(root), "rev-parse", "HEAD")
        if commit:
            # 只看會影響產生結果的路徑（含未追蹤檔）；其他檔案的修改不影響基準
            status = _git(Path(root), "status", "--porcelain", "--", *TEMPLATE_DIRS)
            return {
                "url": _git(Path(root), "remote", "get-url", "origin"),
                "commit": commit,
                "dirty": status is None or bool(status),
            }
    return {"url": None, "commit": None, "dirty": False}


def source_info(root: Path, packaged: bool) -> dict:
    """產生器自己的來源 commit：git 安裝讀 direct_url.json；clone 執行用 git rev-parse；都沒有則 commit 為 None。

    環境變數 CLAUDE_STARTER_SOURCE_COMMIT（與選用的 CLAUDE_STARTER_SOURCE_URL）可覆蓋
    （測試與 CI 用，讓 lock 內容可重現）。
    """
    override = os.environ.get("CLAUDE_STARTER_SOURCE_COMMIT")
    if override is not None:
        url = os.environ.get("CLAUDE_STARTER_SOURCE_URL") or None
        return {"url": url, "commit": override or None, "dirty": False}
    return dict(_source_info(str(root), packaged))
