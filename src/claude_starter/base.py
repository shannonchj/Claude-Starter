"""三方合併的基準：用 lock 記的來源 commit（或 tag）在快取 clone 中產生一份舊版模板。

- 快取：`<CLAUDE_STARTER_CACHE 或 ~/.cache/claude-starter>/<url 的 hash>`，`git clone --filter=blob:none`；
  缺少需要的 commit 時才 fetch，快取存在後可以離線執行
- 產生：`git worktree add --detach` 取出舊版原始碼，執行它自己的相容入口
  `python init.py <stack> <空資料夾>`；舊版 init.py 不接受 `--with-*`，選用 hook 改用 `git show` 從該 commit 取檔
- 注意：會執行來源 repo 中該 commit 的 init.py（也就是 lock 記錄的那個來源的程式碼）
只用標準庫。
"""

import contextlib
import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path

DEFAULT_URL = "https://github.com/shannonchj/Claude-Starter"
GIT_TIMEOUT = 300
RENDER_TIMEOUT = 300


class BaseUnavailable(Exception):
    """取不到基準（離線、commit 或 tag 不存在、舊版 init.py 執行失敗）。"""


def cache_root() -> Path:
    env = os.environ.get("CLAUDE_STARTER_CACHE")
    return Path(env).expanduser() if env else Path.home() / ".cache" / "claude-starter"


def _git(cwd, *args, timeout=GIT_TIMEOUT):
    try:
        return subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise BaseUnavailable(f"git 執行失敗：{exc}") from exc


def cache_repo(url: str) -> Path:
    """回傳 url 的快取 clone（不存在就建立）。"""
    repo = cache_root() / hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
    if (repo / ".git").is_dir():
        return repo
    repo.parent.mkdir(parents=True, exist_ok=True)
    result = _git(
        repo.parent, "clone", "--quiet", "--filter=blob:none", "--no-checkout", url, str(repo)
    )
    if result.returncode != 0:
        raise BaseUnavailable(f"無法 clone {url}：{result.stderr.strip()}")
    return repo


def _commit_of(repo: Path, ref: str):
    result = _git(repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    return result.stdout.strip() if result.returncode == 0 else None


def resolve(url: str, refs):
    """依序嘗試 refs（commit 或 tag），回傳 (快取 repo, 第一個找得到的 commit, 該 ref)。"""
    refs = [r for r in refs if r]
    if not refs:
        raise BaseUnavailable("lock 沒有可用的來源 commit 或版本")
    repo = cache_repo(url)
    fetched = False
    for ref in refs:
        commit = _commit_of(repo, ref)
        if commit is None and not fetched:
            _git(repo, "fetch", "--quiet", "--tags", "origin")
            fetched = True
            commit = _commit_of(repo, ref)
        if commit is None and len(ref) == 40:
            _git(repo, "fetch", "--quiet", "origin", ref)
            commit = _commit_of(repo, ref)
        if commit:
            return repo, commit, ref
    raise BaseUnavailable(f"快取 clone 中找不到：{', '.join(refs)}")


def _show(repo: Path, commit: str, path: str):
    result = subprocess.run(
        ["git", "show", f"{commit}:{path}"], cwd=repo, capture_output=True, check=False
    )
    return result.stdout if result.returncode == 0 else None


def show(repo: Path, commit: str, path: str):
    """commit 中 path 的內容（bytes）；不存在回傳 None。"""
    return _show(repo, commit, path)


def blob(repo: Path, blob_id: str):
    result = subprocess.run(
        ["git", "cat-file", "-p", blob_id], cwd=repo, capture_output=True, check=False
    )
    return result.stdout if result.returncode == 0 else None


def history(repo: Path, paths):
    """改過 paths 的 commit，由新到舊：[(commit, blob id)]；刪除檔案的 commit 不列入。"""
    result = _git(repo, "log", "--format=%x00%H", "--raw", "--no-abbrev", "--", *paths)
    if result.returncode != 0:
        return []
    versions = []
    for chunk in result.stdout.split("\x00")[1:]:
        lines = chunk.strip().splitlines()
        if not lines:
            continue
        commit = lines[0].strip()
        for line in lines[1:]:
            fields = line.split("\t", 1)[0].split()
            if len(fields) >= 4 and line.startswith(":") and set(fields[3]) != {"0"}:
                versions.append((commit, fields[3]))
                break
    return versions


class Renders:
    """同一次 update 中，每個 commit 只產生一次舊版模板；失敗也記住，不重試。"""

    def __init__(self, exit_stack: contextlib.ExitStack, url: str, stack: str, optional):
        self.exit_stack = exit_stack
        self.url = url
        self.stack = stack
        self.optional = optional
        self.cache = {}
        self.used = []

    def repo(self) -> Path:
        return cache_repo(self.url)

    def get(self, refs):
        """回傳 (專案資料夾, commit, ref)；取不到時拋出 BaseUnavailable。"""
        refs = tuple(refs)
        if refs not in self.cache:
            try:
                repo, commit, ref = resolve(self.url, refs)
                root = self.exit_stack.enter_context(
                    rendered(repo, commit, self.stack, self.optional)
                )
                self.cache[refs] = (root, commit, ref)
                self.used.append(f"{ref}（{commit[:12]}）" if ref != commit else commit[:12])
            except BaseUnavailable as exc:
                self.cache[refs] = exc
        result = self.cache[refs]
        if isinstance(result, BaseUnavailable):
            raise result
        return result


@contextlib.contextmanager
def rendered(repo: Path, commit: str, stack: str, optional_files):
    """yield 舊版模板產生的專案資料夾。optional_files：[(專案中的路徑, repo 中的路徑)]（選用 hook）。"""
    with tempfile.TemporaryDirectory(prefix="claude-starter-base-") as tmp:
        worktree = Path(tmp) / "src"
        added = _git(repo, "worktree", "add", "--detach", "--quiet", str(worktree), commit)
        if added.returncode != 0:
            raise BaseUnavailable(f"無法取出 {commit[:12]}：{added.stderr.strip()}")
        try:
            out = Path(tmp) / "project"
            env = dict(os.environ, CLAUDE_CONFIG_DIR=str(Path(tmp) / "claude-home"))
            env.pop("CLAUDE_STARTER_SOURCE_COMMIT", None)
            try:
                result = subprocess.run(
                    [sys.executable, "-X", "utf8", "init.py", stack, str(out)],
                    cwd=worktree,
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=RENDER_TIMEOUT,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise BaseUnavailable(f"舊版 init.py 執行失敗：{exc}") from exc
            if result.returncode != 0 or not out.is_dir():
                detail = (result.stdout + result.stderr).strip().splitlines()[-5:]
                raise BaseUnavailable(f"舊版 init.py 執行失敗：{' / '.join(detail)}")
            for rel, source in optional_files:
                data = _show(repo, commit, source)
                if data is not None:
                    dst = out / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(data)
            yield out
        finally:
            _git(repo, "worktree", "remove", "--force", str(worktree))
            _git(repo, "worktree", "prune")
