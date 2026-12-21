"""claude-starter update：比對 lock、磁碟上的檔案與新版模板，先印出計畫；加 --apply 才在新分支寫入。

使用者改過的檔案永遠不被覆蓋：模板也有變時做三方合併（基準見 base.py）；有衝突或取不到基準時
保留原檔，把新版另存成 `<檔名>.starter-new`，不把衝突標記寫進原檔。
用法：
    claude-starter update [--target <dir>] [--json]
    claude-starter update --apply [--no-commit] [--no-check]
只用標準庫。
"""

import argparse
import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import base, cli, lockfile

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


def classify_files(target: Path, lock, new_files: dict) -> dict:
    """依 3a 的規則把每個檔案分類；回傳 {category: [rel, ...]}。"""
    old_files = (lock or {}).get("files", {})
    actions = {key: [] for key, _ in CATEGORIES}
    for rel in sorted(set(old_files) | set(new_files)):
        if lockfile.is_local(rel):
            continue
        entry, new = old_files.get(rel), new_files.get(rel)
        origin = (entry or {}).get("origin")
        path = target / rel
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


def resolve_merges(target: Path, lock: dict, stack: str, options, new_root: Path, candidates):
    """對「需合併」的檔案做三方合併；回傳 (合併成功 {rel: 內容}, 未合併 {rel: 原因}, 基準說明)。

    只有需要時才取得基準（快取 clone + worktree）；同一個 commit 只產生一次。
    """
    merged, notes, bases, used = {}, {}, {}, []
    url = (lock.get("source") or {}).get("url") or base.DEFAULT_URL
    optional = []
    for option in options:
        name = option[len("with-") :]
        if name in cli.OPTIONAL_HOOKS:
            script, source_dir = cli.OPTIONAL_HOOKS[name]
            optional.append((f".claude/hooks/{script}", f"{source_dir}/{script}"))

    with contextlib.ExitStack() as stack_ctx:

        def base_root(entry):
            refs = _base_refs(lock, entry)
            if refs not in bases:
                try:
                    repo, commit, ref = base.resolve(url, refs)
                    root = stack_ctx.enter_context(base.rendered(repo, commit, stack, optional))
                    bases[refs] = (root, None)
                    used.append(f"{ref}（{commit[:12]}）")
                except base.BaseUnavailable as exc:
                    bases[refs] = (None, str(exc))
            return bases[refs]

        for rel in candidates:
            entry = lock["files"][rel]
            current = _read_text(target / rel)
            new = _read_text(new_root / rel)
            if entry.get("merge") == "sections":
                result, conflicts, needs_base = merge_sections(
                    current, new, entry.get("sections") or {}
                )
                if conflicts and needs_base:
                    root, reason = base_root(entry)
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
        description = "、".join(used) if used else None
        return merged, notes, description


def _rules(settings: dict):
    perms = (settings or {}).get("permissions") or {}
    return {
        (kind, rule) for kind, rules in perms.items() if isinstance(rules, list) for rule in rules
    }


def plan_settings(target: Path, stack: str, lock) -> dict:
    """settings.json 只增不減：計算合併結果，並列出舊版加過、新版拿掉的規則與 hook（只報告）。"""
    path = target / ".claude" / "settings.json"
    existing = None
    if path.exists():
        existing, problem = cli.read_settings(path)
        if problem:
            raise UpdateError(f".claude/settings.json 無法解析（{problem}），請修正後重跑")
    template = cli.template_settings(cli.STACKS / stack)
    if existing is None:
        final, retired = template, []
    else:
        final = cli.merge_into_existing(existing, template, cli.hook_scripts(template))
        final, retired, _ = cli.retire_project_hooks(final)
    old = ((lock or {}).get("managed") or {}).get("settings") or {}
    new_rules = _rules(template)
    stale_rules = sorted(r for r in _rules(old) if r not in new_rules)
    stale_hooks = sorted(set(old.get("hooks") or []) - cli.hook_scripts(template))
    before = _rules(existing) if existing else set()
    added_hooks = cli.hook_scripts(final) - cli.hook_scripts(existing or {})
    return {
        "final": final,
        "changed": final != existing,
        "added_permissions": sorted(f"{k}: {r}" for k, r in _rules(final) - before),
        "added_hooks": sorted(added_hooks),
        "retired_hooks": retired,
        "prune_candidates": [f"{k}: {r}" for k, r in stale_rules] + stale_hooks,
    }


def plan_gitignore(target: Path, stack: str):
    path = target / ".gitignore"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    missing = []
    for src in cli.gitignore_sources(cli.STACKS / stack):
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
    if not plan["has_lock"]:
        out.append(
            "  沒有 lock：已存在且與新版不同的檔案一律視為已修改，只新增缺少的檔案"
            "（反推基準的 --assume-ref 尚未支援）"
        )
    for key, label in CATEGORIES:
        files = plan["actions"][key]
        if files:
            out.append(f"\n{label}（{len(files)}）")
            notes = plan["merge_notes"] if key == "merge" else {}
            out += [f"  - {rel}" + (f"：{notes[rel]}" if rel in notes else "") for rel in files]
    if plan["merge_base"]:
        out.append(f"\n合併基準：{plan['merge_base']}")
    s = plan["settings"]
    if s["changed"]:
        out.append(
            f"\n.claude/settings.json：新增 {len(s['added_permissions'])} 條權限、"
            f"{len(s['added_hooks'])} 個 hook"
        )
        out += [f"  + {r}" for r in s["added_permissions"] + s["added_hooks"]]
        out += [f"  - 移除專案層註冊：{h}（已由全域層註冊）" for h in s["retired_hooks"]]
    if s["prune_candidates"]:
        out.append("\n舊版加過、新版已拿掉（只列出，不移除）：")
        out += [f"  · {r}" for r in s["prune_candidates"]]
    if plan["gitignore"]:
        out.append(f"\n.gitignore：新增 {len(plan['gitignore'])} 條規則")
        out += [f"  + {r}" for r in plan["gitignore"]]
    if plan["lock_changed"]:
        out.append(f"\n{lockfile.LOCK_PATH}：更新")
    if not plan["has_changes"]:
        out.append("\n已是最新，沒有需要套用的變更")
    else:
        out.append(f"\n套用：claude-starter update --apply（在新分支 {plan['branch']}）")
    return "\n".join(out)


def git(target: Path, *args):
    return subprocess.run(
        ["git", *args], cwd=target, capture_output=True, text=True, encoding="utf-8", check=False
    )


def preflight(target: Path, branch: str):
    """前置檢查：git repo、工作目錄乾淨、目標分支不存在；任一不符就停止，不寫任何檔案。"""
    try:
        inside = git(target, "rev-parse", "--is-inside-work-tree")
    except OSError as exc:
        raise UpdateError(f"找不到 git：{exc}") from exc
    if inside.returncode != 0 or inside.stdout.strip() != "true":
        raise UpdateError("目標不是 git repo，未做任何修改（非 git 專案的 --backup-dir 尚未支援）")
    status = git(target, "status", "--porcelain")
    if status.returncode != 0 or status.stdout.strip():
        raise UpdateError("工作目錄有未 commit 的變更，未做任何修改；請先 commit 或 stash")
    if git(target, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}").returncode == 0:
        raise UpdateError(f"分支 {branch} 已存在，未做任何修改；確認後刪除或改名再重跑")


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
    preflight(target, branch)
    created = git(target, "switch", "-c", branch)
    if created.returncode != 0:
        raise UpdateError(f"無法建立分支 {branch}：{created.stderr.strip()}")
    print(f"已建立並切換到分支 {branch}")

    actions, touched = plan["actions"], []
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
        cli.write_json(target / ".claude" / "settings.json", plan["settings"]["final"])
        touched.append(".claude/settings.json")
    if plan["gitignore"]:
        cli.merge_gitignore(target, cli.gitignore_sources(cli.STACKS / plan["stack"]))
        touched.append(".gitignore")
    if lockfile.save(target, build_lock(plan["lock"], new_lock, actions)):
        touched.append(lockfile.LOCK_PATH)

    if not args.no_check:
        run_check(target)

    if args.no_commit:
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

    pending = [rel + STARTER_NEW for rel in actions["merge"] + actions["conflict"]]
    print("\n摘要：")
    for key, label in CATEGORIES:
        if actions[key]:
            print(f"  {label}：{len(actions[key])}")
    if pending:
        print(f"待處理的 {STARTER_NEW}（比對後合併進原檔，再刪除）：")
        print("\n".join(f"  - {p}" for p in pending))
    print(f"不要這次更新：git switch - && git branch -D {branch}")
    return 0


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
    args = parser.parse_args(argv)
    if args.json and args.apply:
        parser.error("--json 只輸出計畫，不能與 --apply 同時使用")

    target = Path(args.target).expanduser().resolve()
    if not target.is_dir():
        print(f"找不到專案資料夾：{target}", file=sys.stderr)
        return 1
    try:
        lock, stack, options = load_context(target, args.stack)
        with rendered(stack, options) as (new_root, new_lock):
            actions = classify_files(target, lock, new_lock["files"])
            merged, merge_notes, merge_base = {}, {}, None
            if actions["merge"]:
                merged, merge_notes, merge_base = resolve_merges(
                    target, lock, stack, options, new_root, actions["merge"]
                )
                actions["merged"] = sorted(merged)
                actions["merge"] = sorted(merge_notes)
            settings = plan_settings(target, stack, lock)
            gitignore = plan_gitignore(target, stack)
            lock_changed = lock != build_lock(lock, new_lock, actions)
            plan = {
                "target": str(target),
                "stack": stack,
                "from": (lock or {}).get("version"),
                "to": new_lock["version"],
                "has_lock": lock is not None,
                "branch": f"chore/claude-starter-v{new_lock['version']}",
                "actions": actions,
                "settings": settings,
                "gitignore": gitignore,
                "lock_changed": lock_changed,
                "merge_notes": merge_notes,
                "merge_base": merge_base,
                "lock": lock,
                "merged_text": merged,
            }
            plan["has_changes"] = bool(
                any(actions[key] for key in WRITES)
                or settings["changed"]
                or gitignore
                or lock_changed
            )
            if args.json:
                public = {k: v for k, v in plan.items() if k not in ("lock", "merged_text")}
                public["settings"] = {k: v for k, v in settings.items() if k != "final"}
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
