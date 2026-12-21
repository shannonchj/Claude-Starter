"""claude-starter update：比對 lock、磁碟上的檔案與新版模板，先印出計畫；加 --apply 才在新分支寫入。

使用者改過的檔案永遠不被覆蓋：模板也有變時做三方合併（基準見 base.py）；有衝突或取不到基準時
保留原檔，把新版另存成 `<檔名>.starter-new`，不把衝突標記寫進原檔。
用法：
    claude-starter update [--target <dir>] [--json] [--to <ref>] [--assume-ref <ref|auto>]
    claude-starter update --apply [--no-commit] [--no-check] [--prune-settings]
    claude-starter update --apply --backup-dir <dir>      # 非 git 專案
只用標準庫。
"""

import argparse
import contextlib
import datetime as dt
import difflib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from . import base, cli, lockfile, migrations

STARTER_NEW = ".starter-new"
CHECK_TIMEOUT = 600
# 分類：(key, 說明)。順序即計畫輸出的順序
CATEGORIES = [
    ("add", "新增"),
    ("update", "未修改、模板有變：直接更新"),
    ("adopt", "內容已與新版相同：只更新 lock"),
    ("remove", "廢棄且未修改：刪除"),
    ("merged", "使用者改過、模板也有變：三方合併成功，寫入原檔"),
    ("merge", f"使用者改過、模板也有變，合併有衝突或沒有基準：不動，新版另存 {STARTER_NEW}"),
    ("conflict", f"路徑衝突，新版新增的檔案已存在：不動，新版另存 {STARTER_NEW}"),
    ("custom", "使用者自訂、模板沒變：不動"),
    ("obsolete_modified", "新版已移除、但檔案被改過：不動"),
    ("deleted", "使用者已刪除：不補回"),
    ("unknown", "沒有 lock 或舊專案，無法判斷是否被修改：不動"),
]
WRITES = ("add", "update", "adopt", "remove", "merged", "merge", "conflict")
# 經過組合（不是直接複製）的檔案：--assume-ref auto 不單獨推測，採用其他檔案最常對到的 commit
COMPOSED = ("CLAUDE.md", "REVIEW.md", ".github/CODEOWNERS")
# lock 不記 hash 的檔案（settings.json、.gitignore 走合併；lock 本身）
NOT_TRACKED = (".claude/settings.json", ".gitignore", lockfile.LOCK_PATH)


class UpdateError(Exception):
    pass


@contextlib.contextmanager
def rendered(stack: str, options):
    """在暫存資料夾用目前安裝的模板產生一份新版專案；yield (資料夾, 它的 lock)。"""
    names = [o[len("with-") :] for o in options if o[len("with-") :] in cli.OPTIONAL_HOOKS]
    with tempfile.TemporaryDirectory(prefix="claude-starter-") as tmp:
        root = Path(tmp) / "project"
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = cli.apply(stack, str(root), False, names)
        if code != 0:
            raise UpdateError(f"產生新版模板失敗：\n{out.getvalue()}")
        yield root, lockfile.load(root)


def scan(root: Path) -> dict:
    """產生結果中每個受管理檔案的 lock 紀錄（與 cli.apply 寫入的一致）。"""
    files = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if path.is_file() and rel not in NOT_TRACKED and not lockfile.is_local(rel):
            files[rel] = scan_entry(path, rel)
    return files


def optional_sources(options):
    """選用 hook 在專案與模板 repo 中的路徑：[(專案路徑, repo 路徑)]。"""
    result = []
    for option in options:
        name = option[len("with-") :]
        if name in cli.OPTIONAL_HOOKS:
            script, source_dir = cli.OPTIONAL_HOOKS[name]
            result.append((f".claude/hooks/{script}", f"{source_dir}/{script}"))
    return result


def installed_templates(stack: str) -> dict:
    return {
        "settings": cli.template_settings(cli.STACKS / stack),
        "gitignore": cli.gitignore_sources(cli.STACKS / stack),
    }


def templates_at(repo: Path, commit: str, stack: str, workdir: Path) -> dict:
    """--to：從 commit 取出 settings 與 gitignore 來源（寫到 workdir，給只吃路徑的合併函式用）。"""
    settings = {}
    for path in ("core/.claude/settings.json", f"stacks/{stack}/settings.stack.json"):
        data = base.show(repo, commit, path)
        if data is not None:
            settings = cli.merge_settings(settings, json.loads(data.decode("utf-8")))
    sources = []
    for index, path in enumerate(("core/.gitignore", f"stacks/{stack}/gitignore")):
        data = base.show(repo, commit, path)
        dst = workdir / f"gitignore-{index}"
        if data is not None:
            dst.write_bytes(data)
        sources.append(dst)
    return {"settings": settings, "gitignore": sources}


def target_from_ref(renders, ref: str, stack: str, options, workdir: Path):
    """--to <ref>：從快取 clone 產生該版模板作為新版；回傳 (資料夾, 新 lock, 模板設定)。"""
    root, commit, _ = renders.get((ref,))
    rendered_lock = None
    try:
        rendered_lock = lockfile.load(root)
    except ValueError:
        pass
    new_lock = {
        "schema": lockfile.SCHEMA,
        "version": (rendered_lock or {}).get("version") or ref,
        "source": {"url": renders.url, "commit": commit, "dirty": False},
        "stack": stack,
        "options": sorted(set(options)),
        "files": scan(root),
        "managed": (rendered_lock or {}).get("managed") or {},
    }
    return root, new_lock, templates_at(renders.repo(), commit, stack, workdir)


def candidate_paths(rel: str, stack: str):
    """直接複製的模板檔在 repo 中可能的來源路徑；經過組合的檔案回傳 []。"""
    if rel in COMPOSED:
        return []
    paths = [f"core/{rel}"]
    for sub in cli.CLAUDE_SUBDIRS:
        prefix = f".claude/{sub}/"
        if rel.startswith(prefix):
            paths.append(f"stacks/{stack}/{sub}/{rel[len(prefix) :]}")
    for sub, dest in cli.ROOT_SUBDIRS.items():
        prefix = f"{dest}/"
        if rel.startswith(prefix):
            paths.append(f"stacks/{stack}/{sub}/{rel[len(prefix) :]}")
    for script, source_dir in cli.OPTIONAL_HOOKS.values():
        if rel == f".claude/hooks/{script}":
            paths.append(f"{source_dir}/{script}")
    return paths


def _blob_id(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\x00" % len(data) + data).hexdigest()


def infer_file(repo: Path, target: Path, rel: str, stack: str):
    """在模板歷史中找與專案檔案相同（或最接近）的版本：回傳 (commit, 是否完全相同, 該版內容) 或 None。"""
    paths = candidate_paths(rel, stack)
    versions = base.history(repo, paths) if paths else []
    if not versions:
        return None
    disk = lockfile.normalize((target / rel).read_bytes())
    for commit, blob_id in versions:  # 由新到舊：取最新的相同版本
        if blob_id == _blob_id(disk):
            return commit, True, disk
    contents = {}
    for commit, blob_id in versions:
        if blob_id not in contents:
            data = base.blob(repo, blob_id)
            contents[blob_id] = lockfile.normalize(data) if data is not None else None
        if contents[blob_id] == disk:
            return commit, True, disk
    text = disk.decode("utf-8", errors="replace")
    best = None
    for commit, blob_id in versions:
        data = contents.get(blob_id)
        if data is None:
            continue
        ratio = difflib.SequenceMatcher(None, text, data.decode("utf-8", errors="replace")).ratio()
        if best is None or ratio > best[0]:
            best = (ratio, commit, data)
    return (best[1], False, best[2]) if best else None


def assume_lock(lock, target: Path, renders, assume_ref: str, new_files: dict):
    """沒有 lock 或有 unknown 檔案時反推基準；回傳 (補好的 lock, 反推結果 {rel: 說明})。

    - 指定 commit / tag：用該版模板的內容當作基準
    - auto：直接複製的檔案逐一在模板歷史中比對（相同 → 確定未修改；不同 → 取最接近的版本，標為推測）；
      CLAUDE.md、REVIEW.md、CODEOWNERS 採用其他檔案最常對到的 commit
    推不出來的檔案維持 unknown（不動）。
    """
    if lock is None:
        scope = [
            rel for rel in new_files if (target / rel).is_file() and not lockfile.is_local(rel)
        ]
        files = {}
    else:
        scope = [r for r, e in lock["files"].items() if e.get("origin") == lockfile.UNKNOWN]
        scope = [rel for rel in scope if (target / rel).is_file()]
        files = dict(lock["files"])
    report, entries = {}, {}

    def from_render(rel, commit, root, guessed):
        path = root / rel
        if not path.is_file():
            return None
        entry = scan_entry(path, rel)
        entry["base"] = commit
        if guessed:
            entry["guessed"] = True
        return entry

    if assume_ref != "auto":
        root, commit, _ = renders.get((assume_ref,))
        for rel in scope:
            entry = from_render(rel, commit, root, False)
            if entry:
                entries[rel] = entry
                report[rel] = f"{assume_ref}（{commit[:12]}）"
        source_commit = commit
    else:
        repo = renders.repo()
        inferred = {}
        for rel in scope:
            found = infer_file(repo, target, rel, renders.stack)
            if found:
                inferred[rel] = found
        exact = Counter(c for c, same, _ in inferred.values() if same)
        common = (exact or Counter(c for c, _, _ in inferred.values())).most_common(1)
        source_commit = common[0][0] if common else None
        for rel, (commit, same, content) in inferred.items():
            entry = {
                "origin": lockfile.TEMPLATE,
                "sha256": lockfile.hash_bytes(content),
                "base": commit,
            }
            if not same:
                entry["guessed"] = True
            entries[rel] = entry
            report[rel] = f"{commit[:12]}（{'相同' if same else '推測'}）"
        composed = [rel for rel in scope if rel in COMPOSED]
        if composed and source_commit:
            try:
                root, _, _ = renders.get((source_commit,))
            except base.BaseUnavailable:
                root = None
            for rel in composed:
                entry = from_render(rel, source_commit, root, True) if root else None
                if entry:
                    entries[rel] = entry
                    report[rel] = f"{source_commit[:12]}（推測：最常對到的 commit）"
    for rel in scope:
        files[rel] = entries.get(rel, {"origin": lockfile.UNKNOWN})
    if lock is None:
        lock = {
            "schema": lockfile.SCHEMA,
            "version": None,
            "source": {"url": renders.url, "commit": source_commit, "dirty": False},
            "stack": renders.stack,
            "options": [],
            "managed": {},
        }
    return dict(lock, files=files), report


def scan_entry(path: Path, rel: str) -> dict:
    entry = {"origin": lockfile.TEMPLATE, "sha256": lockfile.hash_file(path)}
    if rel == "CLAUDE.md":
        entry["merge"] = "sections"
        entry["sections"] = cli.claude_md_sections(_read_text(path))
    return entry


def apply_migrations(lock, target: Path, items):
    """依遷移檔（由舊到新）處理改名，並收集 settings_removed 與 notes。

    改名：lock 記為 template、檔案未修改、新路徑不存在時，lock 紀錄移到新路徑（moved：新路徑 → 磁碟上的舊路徑，
    --apply 時才搬檔）；檔案被改過或新路徑已存在時保留舊檔並列入報告。沒有 lock 時不處理改名。
    """
    report = {"notes": [], "renamed": [], "rename_kept": [], "removed_untracked": []}
    stale_rules, stale_hooks, moved = set(), set(), {}
    files = dict((lock or {}).get("files", {}))
    for item in items:
        if item.get("notes"):
            report["notes"].append(f"{item['version']}：{item['notes']}")
        settings_removed = item.get("settings_removed") or {}
        stale_hooks |= set(settings_removed.get("hooks") or [])
        for kind, rules in (settings_removed.get("permissions") or {}).items():
            stale_rules |= {(kind, rule) for rule in rules}
        for rel in item.get("removed") or []:
            if rel not in files and (target / rel).is_file():
                report["removed_untracked"].append(rel)
        if lock is None:
            continue
        for rename in item.get("renamed") or []:
            src, dst = rename["from"], rename["to"]
            entry = files.get(src)
            disk = target / moved.get(src, src)
            if not entry or entry.get("origin") != lockfile.TEMPLATE or not disk.is_file():
                continue
            if (target / dst).exists():
                report["rename_kept"].append([src, dst, "新路徑已存在"])
            elif lockfile.hash_file(disk) != entry.get("sha256"):
                report["rename_kept"].append([src, dst, "檔案被改過"])
            else:
                files[dst] = files.pop(src)
                moved[dst] = moved.pop(src, src)
    report["renamed"] = sorted([src, dst] for dst, src in moved.items())
    lock = dict(lock, files=files) if lock is not None else None
    return lock, moved, report, sorted(stale_rules), sorted(stale_hooks)


def classify_files(target: Path, lock, new_files: dict, moved=None) -> dict:
    """依 3a 的規則把每個檔案分類；回傳 {category: [rel, ...]}。moved：改名後的路徑 → 磁碟上的舊路徑。"""
    moved = moved or {}
    old_files = (lock or {}).get("files", {})
    actions = {key: [] for key, _ in CATEGORIES}
    for rel in sorted(set(old_files) | set(new_files)):
        if lockfile.is_local(rel):
            continue
        entry, new = old_files.get(rel), new_files.get(rel)
        origin = (entry or {}).get("origin")
        path = target / moved.get(rel, rel)
        disk = lockfile.hash_file(path) if path.is_file() else None
        if new is None:
            if origin == lockfile.TEMPLATE and disk is not None:
                same = disk == entry.get("sha256")
                actions["remove" if same else "obsolete_modified"].append(rel)
            continue
        if origin == lockfile.PREEXISTING and disk is not None:
            continue
        if disk is None:
            actions["deleted" if origin == lockfile.TEMPLATE else "add"].append(rel)
        elif disk == new["sha256"]:
            if entry != new:
                actions["adopt"].append(rel)
        elif origin == lockfile.TEMPLATE:
            if disk == entry.get("sha256"):
                actions["update"].append(rel)
            elif new["sha256"] == entry.get("sha256"):
                actions["custom"].append(rel)
            else:
                actions["merge"].append(rel)
        elif lock is None or origin == lockfile.UNKNOWN:
            actions["unknown"].append(rel)
        else:
            actions["conflict"].append(rel)
    return actions


def _read_text(path: Path) -> str:
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def merge3(current: str, base_text: str, new: str):
    """git merge-file：回傳合併結果；有衝突或失敗回傳 None（不把衝突標記寫進原檔）。"""
    with tempfile.TemporaryDirectory(prefix="claude-starter-merge-") as tmp:
        paths = []
        for name, text in (("current", current), ("base", base_text), ("new", new)):
            path = Path(tmp) / name
            path.write_bytes(text.encode("utf-8"))
            paths.append(str(path))
        try:
            result = subprocess.run(
                ["git", "merge-file", "-p", *paths], capture_output=True, check=False
            )
        except OSError:
            return None
    if result.returncode != 0:
        return None
    return result.stdout.decode("utf-8").replace("\r\n", "\n")


def merge_sections(current: str, new: str, locked: dict, base_text=None):
    """CLAUDE.md 依 `##` 段落合併；回傳 (結果, 衝突段落, 是否需要基準)。

    - 使用者沒動過的段落（hash = lock）換成新版；模板沒變的段落保留使用者版本
    - 兩邊都改過：有基準時做段落內三方合併，合不了或沒有基準列為衝突
    - 模板新增的段落插在新版中前一個段落之後；使用者刪掉的段落不補回；
      模板移除、使用者沒動過的段落刪除；使用者自己加的段落保留
    """
    h = lockfile.hash_text
    base_map = {k: b for k, _, b in cli.claude_md_section_list(base_text)} if base_text else {}
    new_list = cli.claude_md_section_list(new)
    new_map = {k: (heading, body) for k, heading, body in new_list}
    out, conflicts, needs_base = [], [], False
    for key, heading, body in cli.claude_md_section_list(current):
        lock_hash = locked.get(key)
        if key not in new_map:
            if lock_hash is None or h(body) != lock_hash:
                out.append((key, heading, body))
            continue
        new_heading, new_body = new_map[key]
        if h(body) == h(new_body) or (lock_hash is not None and h(new_body) == lock_hash):
            out.append((key, heading, body))
        elif lock_hash is not None and h(body) == lock_hash:
            out.append((key, new_heading, new_body))
        elif lock_hash is not None and key in base_map and h(base_map[key]) == lock_hash:
            merged = merge3(body + "\n", base_map[key] + "\n", new_body + "\n")
            if merged is None:
                conflicts.append(key)
                out.append((key, heading, body))
            else:
                out.append((key, heading, merged.strip("\n")))
        else:
            needs_base = needs_base or lock_hash is not None
            conflicts.append(key)
            out.append((key, heading, body))
    present = {key for key, _, _ in out}
    for index, (key, heading, body) in enumerate(new_list):
        if key in present or key in locked:
            continue
        previous = [k for k, _, _ in new_list[:index] if k in present]
        keys = [k for k, _, _ in out]
        at = keys.index(previous[-1]) + 1 if previous else 0
        out.insert(at, (key, heading, body))
        present.add(key)
    return cli.join_claude_md_sections(out), conflicts, needs_base


def _base_refs(lock: dict, entry: dict):
    source = lock.get("source") or {}
    commit = entry.get("base")
    if commit is None and not source.get("dirty"):
        commit = source.get("commit")
    return (commit, f"v{lock['version']}" if lock.get("version") else None)


def resolve_merges(target: Path, lock: dict, renders, new_root: Path, candidates, moved=None):
    """對「需合併」的檔案做三方合併；回傳 (合併成功 {rel: 內容}, 未合併 {rel: 原因})。

    只有需要時才取得基準（renders：快取 clone + worktree，同一個 commit 只產生一次）。
    """
    merged, notes = {}, {}

    def base_root(entry):
        try:
            return renders.get(_base_refs(lock, entry))[0], None
        except base.BaseUnavailable as exc:
            return None, str(exc)

    for rel in candidates:
        entry = lock["files"][rel]
        try:
            current = _read_text(target / (moved or {}).get(rel, rel))
            new = _read_text(new_root / rel)
        except UnicodeDecodeError:
            # 使用者以其他編碼（例如 Big5）存檔：不合併，新版另存 .starter-new，其他檔案照常預覽
            notes[rel] = "無法以 UTF-8 解碼，不合併"
            continue
        if entry.get("merge") == "sections":
            result, conflicts, needs_base = merge_sections(
                current, new, entry.get("sections") or {}
            )
            if conflicts and needs_base:
                root, _ = base_root(entry)
                base_file = root / rel if root else None
                if base_file is not None and base_file.is_file():
                    result, conflicts, _ = merge_sections(
                        current, new, entry.get("sections") or {}, _read_text(base_file)
                    )
            if conflicts:
                notes[rel] = "段落衝突：" + "、".join(k or "（開頭）" for k in conflicts)
            else:
                merged[rel] = result
            continue
        root, reason = base_root(entry)
        if root is None:
            notes[rel] = f"沒有基準：{reason}"
            continue
        base_file = root / rel
        if not base_file.is_file() or lockfile.hash_file(base_file) != entry.get("sha256"):
            notes[rel] = "基準內容與 lock 不符"
            continue
        result = merge3(current, _read_text(base_file), new)
        if result is None:
            notes[rel] = "有衝突"
        else:
            merged[rel] = result
    return merged, notes


def _rules(settings: dict):
    perms = (settings or {}).get("permissions") or {}
    return {
        (kind, rule) for kind, rules in perms.items() if isinstance(rules, list) for rule in rules
    }


def prune(settings: dict, rules, hooks) -> dict:
    """移除指定的權限規則與引用指定腳本的專案層 hook；清空的 entry 與 event 一併移除。"""
    result = json.loads(json.dumps(settings))
    perms = result.get("permissions") or {}
    for kind, rule in rules:
        if isinstance(perms.get(kind), list) and rule in perms[kind]:
            perms[kind].remove(rule)
    events = result.get("hooks") if isinstance(result.get("hooks"), dict) else {}
    for event in list(events):
        kept_entries = []
        for entry in events[event] if isinstance(events[event], list) else []:
            if isinstance(entry, dict) and isinstance(entry.get("hooks"), list):
                entry["hooks"] = [
                    item for item in entry["hooks"] if cli._item_script(item) not in hooks
                ]
                if not entry["hooks"]:
                    continue
            kept_entries.append(entry)
        if kept_entries:
            events[event] = kept_entries
        else:
            del events[event]
    return result


def plan_settings(target: Path, templates: dict, lock, prune_stale=False, extra=((), ())) -> dict:
    """settings.json 只增不減：計算合併結果，列出舊版加過、新版拿掉的規則與 hook；
    prune_stale（--prune-settings）時才移除它們。"""
    path = target / ".claude" / "settings.json"
    existing = None
    if path.exists():
        existing, problem = cli.read_settings(path)
        if problem:
            raise UpdateError(f".claude/settings.json 無法解析（{problem}），請修正後重跑")
    template = templates["settings"]
    if existing is None:
        final, retired = template, []
    else:
        final = cli.merge_into_existing(existing, template, cli.hook_scripts(template))
        final, retired, _ = cli.retire_project_hooks(final)
    old = ((lock or {}).get("managed") or {}).get("settings") or {}
    new_rules = _rules(template)
    extra_rules, extra_hooks = extra
    stale_rules = sorted({r for r in _rules(old) | set(extra_rules) if r not in new_rules})
    stale_hooks = sorted(
        (set(old.get("hooks") or []) | set(extra_hooks)) - cli.hook_scripts(template)
    )
    stale = [f"{k}: {r}" for k, r in stale_rules] + stale_hooks
    pruned = []
    if prune_stale and stale:
        present = _rules(final)
        scripts = cli.hook_scripts(final)
        pruned = [f"{k}: {r}" for k, r in stale_rules if (k, r) in present]
        pruned += [h for h in stale_hooks if h in scripts]
        final = prune(final, stale_rules, set(stale_hooks))
    before = _rules(existing) if existing else set()
    added_hooks = cli.hook_scripts(final) - cli.hook_scripts(existing or {})
    return {
        "final": final,
        "changed": final != existing,
        "added_permissions": sorted(f"{k}: {r}" for k, r in _rules(final) - before),
        "added_hooks": sorted(added_hooks),
        "retired_hooks": retired,
        "prune_candidates": [] if prune_stale else stale,
        "pruned": pruned,
    }


def plan_gitignore(target: Path, templates: dict):
    path = target / ".gitignore"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    missing = []
    for src in templates["gitignore"]:
        if src.exists():
            for line in src.read_text(encoding="utf-8").splitlines():
                rule = line.strip()
                if rule and not rule.startswith("#") and line not in lines and line not in missing:
                    missing.append(line)
    return missing


def build_lock(lock, new_lock: dict, actions: dict) -> dict:
    """套用後的 lock：寫入或已相同的檔案用新版紀錄；保留原檔的沿用舊紀錄。

    「需合併」的檔案保留舊 hash，並以 `base` 記下該 hash 對應的來源 commit（之後三方合併的基準）。
    """
    files = dict((lock or {}).get("files", {}))
    for rel in actions["add"] + actions["update"] + actions["adopt"] + actions["merged"]:
        files[rel] = new_lock["files"][rel]
    for rel in actions["remove"]:
        files.pop(rel, None)
    old_commit = ((lock or {}).get("source") or {}).get("commit")
    for rel in actions["merge"]:
        entry = dict(files[rel])
        entry.setdefault("base", old_commit)
        files[rel] = entry
    for rel in actions["unknown"]:
        files.setdefault(rel, {"origin": lockfile.UNKNOWN})
    result = {key: value for key, value in new_lock.items() if key != "files"}
    result["files"] = files
    return result


def load_context(target: Path, stack_arg: str):
    """回傳 (lock 或 None, 技術棧, --with-* 參數)；有 lock 時以 lock 為準。"""
    lock = lockfile.load(target)
    stack = lock["stack"] if lock else stack_arg
    if stack not in cli.available_stacks():
        raise UpdateError(f"找不到技術棧：{stack}。可用：{', '.join(cli.available_stacks())}")
    options = lock.get("options", []) if lock else []
    return lock, stack, options


def describe(plan: dict) -> str:
    out = [
        f"claude-starter update：{plan['target']}",
        f"  技術棧 {plan['stack']}；模板版本 {plan['from'] or '（沒有 lock）'} → {plan['to']}",
    ]
    migration = plan["migration"]
    if migration["notes"]:
        out.append("\n版本變更說明：")
        out += [f"  · {note}" for note in migration["notes"]]
    if migration["renamed"]:
        out.append(f"\n新版改名、檔案未修改：搬到新路徑（{len(migration['renamed'])}）")
        out += [f"  - {src} → {dst}" for src, dst in migration["renamed"]]
    if migration["rename_kept"]:
        out.append(f"\n新版改名、但不能搬：保留舊檔（{len(migration['rename_kept'])}）")
        out += [f"  - {src} → {dst}：{why}" for src, dst, why in migration["rename_kept"]]
    if migration["removed_untracked"]:
        out.append("\n新版已移除、但 lock 沒有紀錄（無法確認是否被改過）：不動")
        out += [f"  - {rel}" for rel in migration["removed_untracked"]]
    if plan["assumed"]:
        out.append(f"\n反推基準（{len(plan['assumed'])} 個檔案；計畫確認後才會寫入 lock）：")
        out += [f"  · {rel}：{note}" for rel, note in sorted(plan["assumed"].items())]
    elif not plan["has_lock"]:
        out.append(
            "  沒有 lock：已存在且與新版不同的檔案一律視為已修改，只新增缺少的檔案；"
            "可用 --assume-ref <commit|tag|auto> 反推基準"
        )
    for key, label in CATEGORIES:
        files = plan["actions"][key]
        if files:
            out.append(f"\n{label}（{len(files)}）")
            notes = plan["merge_notes"] if key == "merge" else {}
            out += [f"  - {rel}" + (f"：{notes[rel]}" if rel in notes else "") for rel in files]
    if plan["merge_base"]:
        out.append(f"\n取用的模板版本（快取 clone）：{plan['merge_base']}")
    s = plan["settings"]
    if s["changed"]:
        out.append(
            f"\n.claude/settings.json：新增 {len(s['added_permissions'])} 條權限、"
            f"{len(s['added_hooks'])} 個 hook"
        )
        out += [f"  + {r}" for r in s["added_permissions"] + s["added_hooks"]]
        out += [f"  - 移除專案層註冊：{h}（已由全域層註冊）" for h in s["retired_hooks"]]
        out += [f"  - 移除（--prune-settings）：{r}" for r in s["pruned"]]
    if s["prune_candidates"]:
        out.append("\n舊版加過、新版已拿掉（只列出；加 --prune-settings 才移除）：")
        out += [f"  · {r}" for r in s["prune_candidates"]]
    if plan["gitignore"]:
        out.append(f"\n.gitignore：新增 {len(plan['gitignore'])} 條規則")
        out += [f"  + {r}" for r in plan["gitignore"]]
    if plan["lock_changed"]:
        out.append(f"\n{lockfile.LOCK_PATH}：更新")
    if not plan["has_changes"]:
        out.append("\n已是最新，沒有需要套用的變更")
    else:
        where = f"在新分支 {plan['branch']}" if plan["is_git"] else "非 git 專案需加 --backup-dir"
        out.append(f"\n套用：加上 --apply（{where}）")
    return "\n".join(out)


def git(target: Path, *args):
    return subprocess.run(
        ["git", *args], cwd=target, capture_output=True, text=True, encoding="utf-8", check=False
    )


def is_git_repo(target: Path) -> bool:
    try:
        inside = git(target, "rev-parse", "--is-inside-work-tree")
    except OSError:
        return False
    return inside.returncode == 0 and inside.stdout.strip() == "true"


def preflight(target: Path, branch: str, backup_dir):
    """前置檢查；任一不符就停止，不寫任何檔案。

    git 專案：工作目錄乾淨、目標分支不存在（不用 --backup-dir）；非 git 專案：必須有 --backup-dir。
    """
    if not is_git_repo(target):
        if backup_dir is None:
            raise UpdateError(
                "目標不是 git repo，未做任何修改；非 git 專案請加 --backup-dir <路徑>"
            )
        return
    if backup_dir is not None:
        raise UpdateError("git 專案在新分支套用，可用 git 回復，不使用 --backup-dir")
    status = git(target, "status", "--porcelain")
    if status.returncode != 0 or status.stdout.strip():
        raise UpdateError("工作目錄有未 commit 的變更，未做任何修改；請先 commit 或 stash")
    if git(target, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}").returncode == 0:
        raise UpdateError(f"分支 {branch} 已存在，未做任何修改；確認後刪除或改名再重跑")


def backup(target: Path, backup_dir: Path, rels):
    """把會被修改或刪除的既有檔案複製到 <backup_dir>/backup-<時間>/；回傳備份資料夾。"""
    folder = Path(backup_dir).expanduser().resolve() / f"backup-{dt.datetime.now():%Y%m%d-%H%M%S}"
    for rel in rels:
        src = target / rel
        if src.is_file():
            dst = folder / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def run_check(target: Path):
    script = target / "scripts" / "check.sh"
    if not script.is_file():
        return
    print("\n執行 scripts/check.sh（只報告，不影響結果）")
    try:
        result = subprocess.run(
            ["sh", "scripts/check.sh"],
            cwd=target,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=CHECK_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"  無法執行：{exc}")
        return
    tail = (result.stdout + result.stderr).strip().splitlines()[-20:]
    print("\n".join(f"  {line}" for line in tail))
    print(f"  check.sh exit {result.returncode}")


def apply_plan(target: Path, plan: dict, new_root: Path, new_lock: dict, args) -> int:
    branch = plan["branch"]
    preflight(target, branch, args.backup_dir)
    actions = plan["actions"]
    starter_new = [rel + STARTER_NEW for rel in actions["merge"] + actions["conflict"]]
    settings_rel = ".claude/settings.json"
    renamed = plan["migration"]["renamed"]
    planned = (
        [src for src, _ in renamed]
        + [dst for _, dst in renamed]
        + actions["add"]
        + actions["update"]
        + list(plan["merged_text"])
        + starter_new
        + actions["remove"]
        + ([settings_rel] if plan["settings"]["changed"] else [])
        + ([".gitignore"] if plan["gitignore"] else [])
        + [lockfile.LOCK_PATH]
    )
    created = [rel for rel in planned if not (target / rel).exists()]
    folder = None
    if plan["is_git"]:
        switched = git(target, "switch", "-c", branch)
        if switched.returncode != 0:
            raise UpdateError(f"無法建立分支 {branch}：{switched.stderr.strip()}")
        print(f"已建立並切換到分支 {branch}")
    else:
        folder = backup(target, args.backup_dir, [r for r in planned if r not in created])
        print(f"已備份會被修改或刪除的檔案：{folder}")

    touched = []
    for src, dst in renamed:
        (target / dst).parent.mkdir(parents=True, exist_ok=True)
        os.replace(target / src, target / dst)
        touched += [src, dst]
    for rel in actions["add"] + actions["update"]:
        dst = target / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(new_root / rel, dst)
        touched.append(rel)
    for rel, text in plan["merged_text"].items():
        path = target / rel
        crlf = b"\r\n" in path.read_bytes()
        data = text.replace("\n", "\r\n") if crlf else text
        path.write_bytes(data.encode("utf-8"))
        touched.append(rel)
    for rel in actions["merge"] + actions["conflict"]:
        shutil.copy2(new_root / rel, target / (rel + STARTER_NEW))
        touched.append(rel + STARTER_NEW)
    for rel in actions["remove"]:
        (target / rel).unlink()
        touched.append(rel)
    if plan["settings"]["changed"]:
        cli.write_json(target / settings_rel, plan["settings"]["final"])
        touched.append(settings_rel)
    if plan["gitignore"]:
        cli.merge_gitignore(target, plan["templates"]["gitignore"])
        touched.append(".gitignore")
    if lockfile.save(target, build_lock(plan["lock"], new_lock, actions)):
        touched.append(lockfile.LOCK_PATH)

    if not args.no_check:
        run_check(target)

    if not plan["is_git"]:
        pass
    elif args.no_commit:
        print("\n未 commit（--no-commit）：檢查後自行 commit")
    else:
        message = f"chore: update claude-starter templates to v{plan['to']}"
        added = git(target, "add", "-A", "--", *touched)
        committed = added if added.returncode != 0 else git(target, "commit", "-q", "-m", message)
        if committed.returncode != 0:
            print(
                f"\ncommit 失敗（變更留在分支 {branch} 的工作目錄）：\n"
                f"{(committed.stdout + committed.stderr).strip()}",
                file=sys.stderr,
            )
            return 1
        print(f"\n已 commit：{message}")

    print("\n摘要：")
    for key, label in CATEGORIES:
        if actions[key]:
            print(f"  {label}：{len(actions[key])}")
    if starter_new:
        print(f"待處理的 {STARTER_NEW}（比對後合併進原檔，再刪除）：")
        print("\n".join(f"  - {p}" for p in starter_new))
    if plan["is_git"]:
        print(f"不要這次更新：git switch - && git branch -D {branch}")
    else:
        print(f"不要這次更新：把 {folder} 的檔案複製回專案，並刪除這次新增的檔案：")
        print("\n".join(f"  - {rel}" for rel in created) or "  （沒有新增的檔案）")
    return 0


def resolve_url(args, lock) -> str:
    return (
        args.source
        or ((lock or {}).get("source") or {}).get("url")
        or os.environ.get("CLAUDE_STARTER_SOURCE_URL")
        or base.DEFAULT_URL
    )


def build_plan(target: Path, args, exit_stack) -> tuple:
    """回傳 (plan, 新版資料夾, 新 lock)。"""
    original_lock, stack, options = load_context(target, args.stack)
    renders = base.Renders(
        exit_stack, resolve_url(args, original_lock), stack, optional_sources(options)
    )
    if args.to:
        workdir = Path(exit_stack.enter_context(tempfile.TemporaryDirectory()))
        try:
            new_root, new_lock, templates = target_from_ref(
                renders, args.to, stack, options, workdir
            )
        except base.BaseUnavailable as exc:
            raise UpdateError(f"取不到 --to {args.to}：{exc}") from exc
    else:
        new_root, new_lock = exit_stack.enter_context(rendered(stack, options))
        templates = installed_templates(stack)

    lock, assumed = original_lock, {}
    needs_assume = lock is None or any(
        e.get("origin") == lockfile.UNKNOWN for e in lock["files"].values()
    )
    if args.assume_ref and needs_assume:
        try:
            lock, assumed = assume_lock(lock, target, renders, args.assume_ref, new_lock["files"])
        except base.BaseUnavailable as exc:
            raise UpdateError(f"無法反推基準（--assume-ref {args.assume_ref}）：{exc}") from exc

    items = migrations.between((lock or {}).get("version"), new_lock["version"])
    lock, moved, migration, stale_rules, stale_hooks = apply_migrations(lock, target, items)
    actions = classify_files(target, lock, new_lock["files"], moved)
    merged, merge_notes = {}, {}
    if actions["merge"]:
        merged, merge_notes = resolve_merges(
            target, lock, renders, new_root, actions["merge"], moved
        )
        actions["merged"] = sorted(merged)
        actions["merge"] = sorted(merge_notes)
    settings = plan_settings(
        target, templates, lock, args.prune_settings, (stale_rules, stale_hooks)
    )
    gitignore = plan_gitignore(target, templates)
    lock_changed = original_lock != build_lock(lock, new_lock, actions)
    version = new_lock["version"]
    plan = {
        "target": str(target),
        "stack": stack,
        "from": (original_lock or {}).get("version"),
        "to": version,
        "has_lock": original_lock is not None,
        "is_git": is_git_repo(target),
        "branch": f"chore/claude-starter-v{version}",
        "actions": actions,
        "settings": settings,
        "gitignore": gitignore,
        "lock_changed": lock_changed,
        "merge_notes": merge_notes,
        "merge_base": "、".join(renders.used) or None,
        "assumed": assumed,
        "migration": migration,
        "lock": lock,
        "merged_text": merged,
        "templates": templates,
    }
    plan["has_changes"] = bool(
        any(actions[key] for key in WRITES)
        or migration["renamed"]
        or settings["changed"]
        or gitignore
        or lock_changed
    )
    return plan, new_root, new_lock


def main(argv=None) -> int:
    cli.use_utf8_stdio()
    parser = argparse.ArgumentParser(
        prog="claude-starter update",
        description="依 .claude/claude-starter.lock.json 更新既有專案；預設只印出計畫",
    )
    parser.add_argument("--target", default=".", help="專案路徑（預設為目前所在資料夾）")
    parser.add_argument(
        "--stack",
        default=cli.DEFAULT_STACK,
        help="沒有 lock 時使用的技術棧（有 lock 時以 lock 為準）",
    )
    parser.add_argument("--json", action="store_true", help="計畫輸出成 JSON（不寫入）")
    parser.add_argument(
        "--apply", action="store_true", help="在新分支 chore/claude-starter-v<版本> 套用"
    )
    parser.add_argument("--no-commit", action="store_true", help="--apply 時不 commit")
    parser.add_argument("--no-check", action="store_true", help="--apply 時不執行 scripts/check.sh")
    parser.add_argument(
        "--to", metavar="REF", help="更新到指定的 commit 或 tag（預設為目前安裝的版本）"
    )
    parser.add_argument(
        "--assume-ref",
        metavar="REF",
        help="沒有 lock 或有 unknown 檔案時的基準：commit、tag，或 auto（在模板歷史中比對反推）",
    )
    parser.add_argument(
        "--backup-dir", metavar="DIR", help="非 git 專案的 --apply：先備份會被修改或刪除的檔案"
    )
    parser.add_argument(
        "--prune-settings",
        action="store_true",
        help="移除舊版加過、新版已拿掉的權限規則與 hook",
    )
    parser.add_argument("--source", metavar="URL", help="模板來源 repo（預設為 lock 記錄的網址）")
    args = parser.parse_args(argv)
    if args.json and args.apply:
        parser.error("--json 只輸出計畫，不能與 --apply 同時使用")

    target = Path(args.target).expanduser().resolve()
    if not target.is_dir():
        print(f"找不到專案資料夾：{target}", file=sys.stderr)
        return 1
    try:
        with contextlib.ExitStack() as exit_stack:
            plan, new_root, new_lock = build_plan(target, args, exit_stack)
            if args.json:
                hidden = ("lock", "merged_text", "templates")
                public = {k: v for k, v in plan.items() if k not in hidden}
                public["settings"] = {k: v for k, v in plan["settings"].items() if k != "final"}
                print(json.dumps(public, ensure_ascii=False, indent=2))
                return 0
            print(describe(plan))
            if not args.apply or not plan["has_changes"]:
                return 0
            print()
            return apply_plan(target, plan, new_root, new_lock, args)
    except (UpdateError, ValueError) as exc:
        print(f"錯誤：{exc}", file=sys.stderr)
        return 1
