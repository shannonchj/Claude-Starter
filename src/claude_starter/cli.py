#!/usr/bin/env python3
"""claude-starter：將 core/ 與指定技術棧組合後複製到目標專案。

用法（在新專案資料夾中執行）：
    claude-starter --list
    claude-starter [--stack <stack>] [--target <dir>] [--force]
"""

import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path

from . import __version__, lockfile


def _templates_root() -> Path:
    """安裝後的模板在套件內的 templates/；在 repo 中開發時直接用 repo 根目錄。"""
    packaged = Path(__file__).resolve().parent / "templates"
    if (packaged / "core").is_dir():
        return packaged
    return Path(__file__).resolve().parents[2]


ROOT = _templates_root()
PACKAGED = ROOT.name == "templates"
CORE = ROOT / "core"
STACKS = ROOT / "stacks"
MARKER = "<!-- @@STACK@@ -->"
# 與 core/.github/scripts/review_plan.py 的 SCOPE_BLOCK 相同
SCOPE_BLOCK = re.compile(r"^```review-scope[ \t]*\r?\n(.*?)^```", re.MULTILINE | re.DOTALL)
DEFAULT_STACK = "python-fastapi"
GUARD = "block_dangerous_bash.py"
# 選用 hook：預設不複製；指定時複製腳本並註冊到 .claude/settings.local.json（不進 git）。
# 名稱 → (腳本, 來源資料夾相對於模板根目錄)。註冊內容見 optional_local_settings()
OPTIONAL_HOOKS = {
    "notify": ("notify.py", "core/.claude/hooks"),
    # 專案層的 Bash guard 會讓內建 /steward 的 watch 拒絕啟動，所以只放 settings.local.json，給不用
    # /steward 又無法部署全域層的機器（正本在 user/hooks/，打包進 wheel 的 templates/user/hooks/）
    "bash-guard": (GUARD, "user/hooks"),
}
LOCAL_EXAMPLE = ".claude/settings.local.json.example"
BASH_GUARD_LOCAL = {
    "hooks": {
        "PreToolUse": [
            {
                "matcher": "Bash",
                "hooks": [
                    {
                        "type": "command",
                        "command": 'sh "$CLAUDE_PROJECT_DIR"/.claude/hooks/run_hook.sh guard '
                        + GUARD,
                    }
                ],
            }
        ]
    }
}
# stack 中複製到 .claude/<sub>/ 的子資料夾，與複製到專案根目錄的子資料夾（stack 名稱 → 目標路徑）
CLAUDE_SUBDIRS = ("hooks", "skills", "agents", "rules")
ROOT_SUBDIRS = {"scripts": "scripts", "github": ".github", "docs": "docs"}
CODEOWNERS = ".github/CODEOWNERS"
# 作業系統產生的雜物，不複製到目標專案
JUNK_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini"}


def available_stacks():
    return sorted(p.name for p in STACKS.iterdir() if p.is_dir() and not p.name.startswith("_"))


def copy_tree(src: Path, dst: Path, force: bool, skip=()):
    copied, skipped = [], []
    for path in sorted(src.rglob("*")):
        rel = path.relative_to(src)
        if (
            path.is_dir()
            or rel.as_posix() in skip
            or path.name == ".gitkeep"
            or path.name in JUNK_NAMES
            or "__pycache__" in rel.parts
            or path.suffix == ".pyc"
        ):
            continue
        target = dst / rel
        if target.exists() and not force:
            skipped.append(rel.as_posix())
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        copied.append(rel.as_posix())
    return copied, skipped


def merge_settings(base: dict, extra: dict) -> dict:
    result = json.loads(json.dumps(base))
    for key, value in extra.items():
        if key == "permissions":
            perms = result.setdefault("permissions", {})
            for kind, rules in value.items():
                if isinstance(rules, list):
                    current = perms.setdefault(kind, [])
                    current.extend(r for r in rules if r not in current)
                else:
                    perms[kind] = rules
        elif key == "hooks":
            hooks = result.setdefault("hooks", {})
            for event, entries in value.items():
                current = hooks.setdefault(event, [])
                # 與既有 entry 完全相同就略過，避免同一個 hook 被註冊兩次
                current.extend(json.loads(json.dumps(e)) for e in entries if e not in current)
        elif key == "skillOverrides" and isinstance(value, dict):
            result.setdefault("skillOverrides", {}).update(value)
        elif key.startswith("_"):
            continue
        else:
            result[key] = value
    return result


# 產生的格式：sh "$CLAUDE_PROJECT_DIR"/.claude/hooks/run_hook.sh guard <script>
# 舊格式：python3 -X utf8 "$CLAUDE_PROJECT_DIR"/.claude/hooks/<script>
HOOK_SCRIPT = re.compile(r"\.claude/hooks/(?:run_hook\.sh\s+\w+\s+)?([\w.-]+\.py)")


def _hook_items(settings: dict):
    """逐一產生 (event, matcher, hook 項目)；忽略格式不符的部分。"""
    hooks = settings.get("hooks")
    if not isinstance(hooks, dict):
        return
    for event, entries in hooks.items():
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("hooks"), list):
                continue
            for item in entry["hooks"]:
                yield event, entry.get("matcher"), item


def _item_script(item):
    command = item.get("command") if isinstance(item, dict) else None
    if not isinstance(command, str):
        return None
    match = HOOK_SCRIPT.search(command)
    return match.group(1) if match else None


def hook_scripts(settings: dict) -> set:
    """settings 中所有 hook 指令引用的 `.claude/hooks/<name>.py` 檔名（run_hook.sh 本身不算）。"""
    scripts = {_item_script(item) for _, _, item in _hook_items(settings)}
    scripts.discard(None)
    return scripts


# 已從專案層移到全域層（scripts/install_user.py 部署到 ~/.claude/hooks/）的 hook。
# 專案註冊 Bash 的 PreToolUse hook 時，內建 /steward 的 watch 會拒絕啟動
RETIRED_HOOKS = ("block_dangerous_bash.py",)
PROJECT_DIR_VAR = "$CLAUDE_PROJECT_DIR"
# 使用者層的 hook 指令：<claude_home>/hooks/<script>（claude_home 可由 CLAUDE_CONFIG_DIR 指定任意路徑）
USER_HOOK_SCRIPT = re.compile(r"[/\\]hooks[/\\]([\w.-]+\.py)")


def user_settings_path() -> Path:
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    home = Path(env).expanduser() if env else Path.home() / ".claude"
    return home / "settings.json"


def globally_deployed(script: str) -> bool:
    """使用者層 settings 已註冊 script（指令不經 $CLAUDE_PROJECT_DIR）時回傳 True；讀不到或無法解析時 False。"""
    path = user_settings_path()
    if not path.exists():
        return False
    settings, problem = read_settings(path)
    if problem or not isinstance(settings, dict):
        return False
    for _, _, item in _hook_items(settings):
        command = item.get("command") if isinstance(item, dict) else None
        if not isinstance(command, str) or PROJECT_DIR_VAR in command:
            continue
        if script in USER_HOOK_SCRIPT.findall(command):
            return True
    return False


def retire_project_hooks(settings: dict, retired=RETIRED_HOOKS):
    """移除專案 settings 中引用 retired 腳本的 hook 項目，但只在該腳本已部署到全域層時移除（多擋）。

    回傳 (新 settings, 已移除的腳本, 因全域未部署而保留的腳本)。清空的 entry 與 event 一併移除。
    """
    result = json.loads(json.dumps(settings))
    present = {
        _item_script(item)
        for _, _, item in _hook_items(result)
        if _item_script(item) in retired and PROJECT_DIR_VAR in item.get("command", "")
    }
    removable = {s for s in present if globally_deployed(s)}
    kept = sorted(present - removable)
    hooks = result.get("hooks")
    if removable and isinstance(hooks, dict):
        for event in list(hooks):
            entries = hooks[event]
            if not isinstance(entries, list):
                continue
            kept_entries = []
            for entry in entries:
                if isinstance(entry, dict) and isinstance(entry.get("hooks"), list):
                    entry["hooks"] = [
                        item
                        for item in entry["hooks"]
                        if not (
                            _item_script(item) in removable
                            and PROJECT_DIR_VAR in item.get("command", "")
                        )
                    ]
                    if not entry["hooks"]:
                        continue
                kept_entries.append(entry)
            if kept_entries:
                hooks[event] = kept_entries
            else:
                del hooks[event]
    return result, sorted(removable), kept


def merge_into_existing(existing: dict, template: dict, managed_scripts) -> dict:
    """把模板 settings 合併進既有 settings，既有內容優先保留。

    - permissions：清單取聯集，保持既有順序，模板新增的項目接在後面；純量保留既有值
    - hooks：引用 managed_scripts 的舊 hook 項目，若與模板同 event、同 matcher 的項目不同，
      就移除該項目（hooks 清空的 entry、entry 清空的 event 一併移除），再加入模板版本；
      已存在的項目不重複加入，所以重複執行結果相同
    - skillOverrides：逐項合併，既有設定已有的 skill 保留既有值
    - 其他鍵（`_` 開頭除外）：既有設定沒有時才加入
    """
    result = json.loads(json.dumps(existing))
    template_items = [
        (event, matcher, item)
        for event, matcher, item in _hook_items(template)
        if not str(event).startswith("_")
    ]

    hooks = result.get("hooks")
    if isinstance(hooks, dict):
        for event in list(hooks):
            entries = hooks[event]
            if not isinstance(entries, list):
                continue
            kept_entries = []
            for entry in entries:
                if not isinstance(entry, dict) or not isinstance(entry.get("hooks"), list):
                    kept_entries.append(entry)
                    continue
                matcher = entry.get("matcher")
                entry["hooks"] = [
                    item
                    for item in entry["hooks"]
                    if _item_script(item) not in managed_scripts
                    or (event, matcher, item) in template_items
                ]
                if entry["hooks"]:
                    kept_entries.append(entry)
            if kept_entries:
                hooks[event] = kept_entries
            else:
                del hooks[event]

    for key, value in template.items():
        if key.startswith("_"):
            continue
        if key == "permissions" and isinstance(value, dict):
            perms = result.setdefault("permissions", {})
            for kind, rules in value.items():
                if isinstance(rules, list) and isinstance(perms.get(kind, []), list):
                    current = perms.setdefault(kind, [])
                    current.extend(r for r in rules if r not in current)
                else:
                    perms.setdefault(kind, rules)
        elif key == "hooks" and isinstance(value, dict):
            hooks = result.setdefault("hooks", {})
            for event, entries in value.items():
                current = hooks.setdefault(event, [])
                for entry in entries:
                    present = [
                        item
                        for e in current
                        if isinstance(e, dict) and e.get("matcher") == entry.get("matcher")
                        for item in (e.get("hooks") or [])
                    ]
                    missing = [item for item in entry["hooks"] if item not in present]
                    if missing:
                        new_entry = json.loads(json.dumps(entry))
                        new_entry["hooks"] = missing
                        current.append(new_entry)
        elif key == "skillOverrides" and isinstance(value, dict):
            current = result.setdefault("skillOverrides", {})
            if isinstance(current, dict):
                for name, state in value.items():
                    current.setdefault(name, state)
        elif key not in result:
            result[key] = json.loads(json.dumps(value))
    return result


def _outside_fence(lines):
    """回傳每一行是否在 code fence（``` 或 ~~~）之外；fence 標記行本身視為 fence 內。"""
    flags, fence = [], None
    for line in lines:
        mark = line.lstrip()[:3]
        if fence is None and mark in ("```", "~~~"):
            fence = mark
            flags.append(False)
        elif fence is not None and mark == fence:
            fence = None
            flags.append(False)
        else:
            flags.append(fence is None)
    return flags


def _is_heading(line: str, outside: bool) -> bool:
    return outside and line.startswith("## ")


def split_sections(text: str):
    """切成 [(標題行, 內容行)]，只認 code fence 外的 `## ` 二級標題；第一個標題之前的內容丟棄。"""
    lines = text.splitlines()
    sections, heading, body = [], None, []
    for line, outside in zip(lines, _outside_fence(lines)):
        if _is_heading(line, outside):
            if heading is not None:
                sections.append((heading, body))
            heading, body = line.strip(), []
        elif heading is not None:
            body.append(line)
    if heading is not None:
        sections.append((heading, body))
    return sections


def claude_md_section_list(text: str):
    """切成 [(key, 標題行, 內容)]，保留順序：key 為 "" 表示第一個 `##` 之前的內容（標題行為 None）。

    只認 code fence 外的 `## `；內容去掉前後空行（CRLF 視同 LF）。重複的標題 key 加上 ` (2)`、` (3)`。
    """
    lines = text.splitlines()
    parts, heading, body = [], None, []
    for line, outside in zip(lines, _outside_fence(lines)):
        if _is_heading(line, outside):
            parts.append((heading, body))
            heading, body = line.strip(), []
        else:
            body.append(line)
    parts.append((heading, body))
    result, seen = [], set()
    for heading, body in parts:
        key, name, n = heading or "", heading or "", 1
        while name in seen:
            n += 1
            name = f"{key} ({n})"
        seen.add(name)
        result.append((name, heading, "\n".join(body).strip("\n")))
    return result


def claude_md_sections(text: str) -> dict:
    """lock 用的段落 hash：{"": 第一個 `##` 之前的內容, "<完整 ## 標題行>": 段落內容}（見 claude_md_section_list）。"""
    return {key: lockfile.hash_text(body) for key, _, body in claude_md_section_list(text)}


def join_claude_md_sections(sections) -> str:
    """claude_md_section_list 的反向：段落之間空一行。"""
    blocks = []
    for _, heading, body in sections:
        block = "\n".join(part for part in (heading, body) if part)
        if block:
            blocks.append(block)
    return "\n\n".join(blocks) + "\n"


def merge_claude_md(base: str, stack: str) -> str:
    """stack 中與 base 同名的 `##` 段落取代 base 內容，其餘段落插入 MARKER 位置。

    - 只認 code fence 外的標題與 MARKER
    - base 有重複標題時只取代第一個
    - 多個 MARKER 時插入第一個位置，其餘移除；沒有 MARKER 時附加在檔尾
    """
    lines = base.splitlines()
    extra = []
    for heading, body in split_sections(stack):
        body = "\n".join(body).strip("\n").splitlines()
        outside = _outside_fence(lines)
        start = next(
            (i for i, line in enumerate(lines) if outside[i] and line.strip() == heading), None
        )
        if start is None:
            extra += [heading, *body, ""]
            continue
        start += 1
        end = start
        while end < len(lines) and not (
            _is_heading(lines[end], outside[end]) or (outside[end] and lines[end] == MARKER)
        ):
            end += 1
        lines[start:end] = [*body, ""]
    outside = _outside_fence(lines)
    markers = [i for i, line in enumerate(lines) if outside[i] and line == MARKER]
    if markers:
        for i in reversed(markers[1:]):
            del lines[i]
        lines[markers[0] : markers[0] + 1] = extra
    elif extra:
        lines += ["", *extra]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).rstrip() + "\n"


def inject_review_scope(review_md: str, scope_file: Path) -> str:
    """用 stack 的 review-scope.txt（去掉註解與空行）取代 REVIEW.md 的 review-scope 區塊內容。

    只處理第一個 review-scope 區塊（與 review_plan.py 讀取行為一致）；scope 檔不存在、
    沒有有效規則或 REVIEW.md 沒有區塊時，原文回傳。
    """
    if not scope_file.exists() or not SCOPE_BLOCK.search(review_md):
        return review_md
    rules = [
        line.strip()
        for line in scope_file.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    if not rules:
        return review_md
    block = "```review-scope\n" + "\n".join(rules) + "\n```"
    return SCOPE_BLOCK.sub(lambda _: block, review_md, count=1)


def compose_codeowners(core_text: str, stack_file: Path) -> str:
    """core 的 CODEOWNERS 後面接上 stack 的 codeowners.txt（去掉註解與空行）。"""
    if not stack_file.exists():
        return core_text
    rules = [
        line.rstrip()
        for line in stack_file.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    if not rules:
        return core_text
    return core_text.rstrip("\n") + "\n" + "\n".join(rules) + "\n"


def _gitignore_paragraphs(text: str):
    """切成 [(註解, 規則)]：空行或「規則之後出現的註解」開始新段落。"""
    paragraphs, comments, rules = [], [], []
    for line in text.splitlines():
        if not line.strip() or (line.startswith("#") and rules):
            if comments or rules:
                paragraphs.append((comments, rules))
            comments, rules = [], []
        if line.startswith("#"):
            comments.append(line)
        elif line.strip():
            rules.append(line)
    if comments or rules:
        paragraphs.append((comments, rules))
    return paragraphs


def merge_gitignore(target: Path, sources):
    """把各來源檔中目標專案還沒有的規則，連同所屬註解一起追加到 .gitignore。

    - 以段落為單位：段落中有新規則時，段落註解跟著第一條新規則加入（目標已有的註解不重複）
    - gitignore 後面的規則會覆蓋前面：新規則之後的 negation（`!`）即使目標已有也再加一次，
      避免例如 `.env.*` 被補在既有的 `!.env.example` 之後而讓例外失效
    - 沒有新規則時不寫檔，重複執行結果相同
    """
    gitignore = target / ".gitignore"
    lines = gitignore.read_text(encoding="utf-8").splitlines() if gitignore.exists() else []
    added = 0
    for src in sources:
        if not src.exists():
            continue
        block = []
        for comments, rules in _gitignore_paragraphs(src.read_text(encoding="utf-8")):
            new = [r for r in dict.fromkeys(rules) if r not in lines and r not in block]
            if not new:
                continue
            after_first = rules[rules.index(new[0]) :]
            to_add = [r for r in dict.fromkeys(after_first) if r in new or r.startswith("!")]
            header = [c for c in comments if c not in lines and c not in block]
            if block:
                block.append("")
            block.extend(header)
            block.extend(to_add)
            added += len(new)
        if block:
            if lines and lines[-1].strip():
                lines.append("")
            lines.extend(block)
    if added:
        gitignore.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"  更新：.gitignore（新增 {added} 條規則）")


def write_if_allowed(path: Path, content: str, force: bool, label: str) -> bool:
    """回傳是否寫入。"""
    if path.exists() and not force:
        print(f"  略過（已存在）：{label}")
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    print(f"  產生：{label}")
    return True


def read_settings(path: Path):
    """讀取 settings JSON；回傳 (dict 或 None, 問題描述或 None)。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return None, str(exc)
    if not isinstance(data, dict):
        return None, "最上層不是 JSON object"
    for key in ("permissions", "hooks"):
        if key in data and not isinstance(data[key], dict):
            return None, f"{key} 不是 JSON object"
    return data, None


def write_json(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _permission_count(settings: dict) -> int:
    perms = settings.get("permissions") or {}
    return sum(len(v) for v in perms.values() if isinstance(v, list))


def use_utf8_stdio():
    """Windows 上輸出被導向（pipe、檔案）時預設是 cp950，中文會變亂碼；統一改成 UTF-8。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def print_stacks():
    print("可用技術棧：")
    for name in available_stacks():
        print(f"  - {name}{'（預設）' if name == DEFAULT_STACK else ''}")


def optional_local_settings(selected) -> dict:
    """指定選用 hook 的註冊段落：notify 取自 settings.local.json.example，bash-guard 為 BASH_GUARD_LOCAL。"""
    result = {"hooks": {}}
    if "notify" in selected:
        example = json.loads((CORE / LOCAL_EXAMPLE).read_text(encoding="utf-8"))
        result["hooks"]["Notification"] = example["hooks"]["Notification"]
    if "bash-guard" in selected:
        result = merge_settings(result, BASH_GUARD_LOCAL)
    return result


def install_optional_hooks(target: Path, selected, force: bool, recorder=None):
    for name in selected:
        script, source = OPTIONAL_HOOKS[name]
        rel = f".claude/hooks/{script}"
        dst = target / rel
        if dst.exists() and not force:
            print(f"  略過（已存在）：{rel}")
            if recorder is not None:
                recorder.skipped(rel, dst, (ROOT / source / script).read_bytes())
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / source / script, dst)
            print(f"  複製：{rel}")
            if recorder is not None:
                recorder.written(rel, dst)
    local_path = target / ".claude" / "settings.local.json"
    current = json.loads(local_path.read_text(encoding="utf-8")) if local_path.exists() else {}
    merged = merge_settings(current, optional_local_settings(selected))
    if merged != current:
        local_path.write_text(
            json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print("  更新：.claude/settings.local.json（註冊選用 hooks，不進 git）")
    if "bash-guard" in selected:
        print(
            f"  注意：{GUARD} 註冊在專案層（settings.local.json），此專案的 /steward watch 將無法啟動",
            file=sys.stderr,
        )


def template_settings(stack_dir: Path) -> dict:
    """core 的 settings.json 合併 stack 的 settings.stack.json。"""
    settings = json.loads((CORE / ".claude" / "settings.json").read_text(encoding="utf-8"))
    stack_settings_path = stack_dir / "settings.stack.json"
    if stack_settings_path.exists():
        settings = merge_settings(
            settings, json.loads(stack_settings_path.read_text(encoding="utf-8"))
        )
    return settings


def gitignore_sources(stack_dir: Path):
    return [CORE / ".gitignore", stack_dir / "gitignore"]


def record_text(recorder, target: Path, rel: str, content: str, force: bool, sections=None):
    """write_if_allowed 並把結果記進 lock。"""
    path = target / rel
    if write_if_allowed(path, content, force, rel):
        recorder.written(rel, path, sections)
    else:
        recorder.skipped(rel, path, content.encode("utf-8"), sections)


def managed_entries(settings: dict, sources) -> dict:
    """lock 的 managed：模板加入 settings.json 的權限規則、hook 腳本、skillOverrides，與 .gitignore 規則。

    update 用它判斷哪些項目是 claude-starter 加的（新版拿掉時才能列為可移除）。sources：gitignore 來源檔。
    """
    perms = settings.get("permissions") or {}
    rules = []
    for src in sources:
        if src.exists():
            for line in src.read_text(encoding="utf-8").splitlines():
                if line.strip() and not line.startswith("#") and line not in rules:
                    rules.append(line)
    return {
        "settings": {
            "permissions": {k: list(v) for k, v in sorted(perms.items()) if isinstance(v, list)},
            "hooks": sorted(hook_scripts(settings)),
            "skillOverrides": sorted(settings.get("skillOverrides") or {}),
        },
        "gitignore": rules,
    }


def apply(stack: str, target_dir: str, force: bool, optional=()) -> int:
    """把 core + stack 套用到 target_dir；回傳 exit code。"""
    # 只接受 available_stacks() 的名稱，避免 `--stack ../xxx` 跳出 stacks/
    if stack not in available_stacks():
        print(f"找不到技術棧：{stack}。可用：{', '.join(available_stacks())}")
        return 1
    stack_dir = STACKS / stack

    target = Path(target_dir).expanduser().resolve()
    if target.exists() and not target.is_dir():
        print(f"目標路徑不是資料夾：{target}", file=sys.stderr)
        return 1

    # 寫入任何檔案前先確認既有 settings.json 可以合併，避免「hook 已複製、未註冊」的半套狀態
    settings_path = target / ".claude" / "settings.json"
    existing = None
    if settings_path.exists():
        existing, problem = read_settings(settings_path)
        if problem:
            print(
                f"既有 .claude/settings.json 無法解析（{problem}），未做任何修改；請修正或手動合併",
                file=sys.stderr,
            )
            return 1
    try:
        previous_lock = lockfile.load(target)
    except ValueError as exc:
        print(f"{exc}，未做任何修改；請修正或刪除該檔後重跑", file=sys.stderr)
        return 1
    # 沒有 lock、但已經是 claude-starter 專案（有啟動器）：已存在且與模板不同的檔案記為 unknown
    legacy = previous_lock is None and (target / ".claude" / "hooks" / "run_hook.sh").exists()
    recorder = lockfile.Recorder((previous_lock or {}).get("files"), legacy)

    target.mkdir(parents=True, exist_ok=True)
    print(f"套用 core + {stack} → {target}")

    # 1. 複製 core（CLAUDE.base.md、REVIEW.md、settings.json、.gitignore 另外處理）
    copied, skipped = copy_tree(
        CORE,
        target,
        force,
        skip={"CLAUDE.base.md", "REVIEW.md", ".claude/settings.json", ".gitignore", CODEOWNERS}
        | {
            f".claude/hooks/{script}"
            for script, source in OPTIONAL_HOOKS.values()
            if source == "core/.claude/hooks"
        },
    )
    for f in copied:
        print(f"  複製：{f}")
        recorder.written(f, target / f)
    for f in skipped:
        print(f"  略過（已存在）：{f}")
        recorder.skipped(f, target / f, (CORE / f).read_bytes())

    # 2. 組合 CLAUDE.md：stack 的同名段落取代 base 佔位，其餘插入 @@STACK@@
    base = (CORE / "CLAUDE.base.md").read_text(encoding="utf-8")
    stack_md_path = stack_dir / "CLAUDE.stack.md"
    stack_md = stack_md_path.read_text(encoding="utf-8") if stack_md_path.exists() else ""
    claude_md_existed = (target / "CLAUDE.md").exists()
    claude_md = merge_claude_md(base, stack_md)
    record_text(recorder, target, "CLAUDE.md", claude_md, force, claude_md_sections(claude_md))
    if claude_md_existed and not force:
        print("    既有 CLAUDE.md 未修改，新增的段落請參考 README「升級既有專案」")

    # 2b. REVIEW.md：注入 stack 的 review-scope
    review_md = inject_review_scope(
        (CORE / "REVIEW.md").read_text(encoding="utf-8"), stack_dir / "review-scope.txt"
    )
    record_text(recorder, target, "REVIEW.md", review_md, force)

    # 2c. CODEOWNERS：core 的強制層路徑 + stack 的 codeowners.txt
    if (CORE / CODEOWNERS).exists():
        codeowners = compose_codeowners(
            (CORE / CODEOWNERS).read_text(encoding="utf-8"), stack_dir / "codeowners.txt"
        )
        record_text(recorder, target, CODEOWNERS, codeowners, force)

    # 3. 合併 settings.json
    settings = template_settings(stack_dir)
    managed = hook_scripts(settings)
    if existing is None:
        final_settings = settings
        write_json(settings_path, settings)
        print("  產生：.claude/settings.json")
    else:
        final_settings = merge_into_existing(existing, settings, managed)
        final_settings, retired, kept = retire_project_hooks(final_settings)
        for script in retired:
            print(f"  移除專案層註冊：{script}（已由全域層 ~/.claude/settings.json 註冊）")
        for script in kept:
            print(
                f"  警告：保留專案層的 {script} 註冊：全域層尚未部署。"
                "執行 claude-starter user install 後重跑本指令即可移除；"
                "保留時內建 /steward 的 watch 無法啟動",
                file=sys.stderr,
            )
        if final_settings == existing:
            print("  已是最新：.claude/settings.json")
        else:
            write_json(settings_path, final_settings)
            rules = _permission_count(final_settings) - _permission_count(existing)
            before = list(_hook_items(existing))
            added = sum(1 for h in _hook_items(final_settings) if h not in before)
            print(f"  合併：.claude/settings.json（新增 {rules} 條權限、{added} 個 hook）")

    # 3b. 選用 hooks（--with-notify、--with-bash-guard）
    if optional:
        install_optional_hooks(target, optional, force, recorder)

    # 4. 複製 stack 的 hooks / skills / agents / rules（rules 為路徑範圍規則，放到 .claude/rules/）
    destinations = [(sub, f".claude/{sub}") for sub in CLAUDE_SUBDIRS]
    destinations += list(ROOT_SUBDIRS.items())
    for sub, dest in destinations:
        src = stack_dir / sub
        if src.is_dir():
            c, s = copy_tree(src, target / dest, force)
            for f in c:
                print(f"  複製：{dest}/{f}")
                recorder.written(f"{dest}/{f}", target / dest / f)
            for f in s:
                print(f"  略過（已存在）：{dest}/{f}")
                recorder.skipped(f"{dest}/{f}", target / dest / f, (src / f).read_bytes())

    # hooks 與 scripts/*.sh 設為可執行
    hooks_dir = target / ".claude" / "hooks"
    executables = list(hooks_dir.glob("*.py")) if hooks_dir.is_dir() else []
    scripts_dir = target / "scripts"
    if scripts_dir.is_dir() and (stack_dir / "scripts").is_dir():
        executables += [scripts_dir / p.name for p in (stack_dir / "scripts").glob("*.sh")]
    for h in executables:
        if h.is_file():
            h.chmod(h.stat().st_mode | 0o111)

    # 5. .gitignore：合併 core 與 stack 的規則，只追加目標專案缺少的行
    merge_gitignore(target, gitignore_sources(stack_dir))
    if optional:
        ignored = (target / ".gitignore").read_text(encoding="utf-8").splitlines()
        if ".claude/settings.local.json" not in ignored:
            print(
                "  警告：.gitignore 沒有 .claude/settings.local.json，請手動加入", file=sys.stderr
            )

    # 6. 安全網：模板會註冊、而且已複製到 .claude/hooks/ 的腳本，都要在最終設定中被引用
    local_path = target / ".claude" / "settings.local.json"
    local_settings = read_settings(local_path)[0] if local_path.exists() else None
    registered = hook_scripts(final_settings) | hook_scripts(local_settings or {})
    copied_hooks = {p.name for p in hooks_dir.glob("*.py")} if hooks_dir.is_dir() else set()
    missing = sorted((copied_hooks & managed) - registered)
    if missing:
        print(f"警告：以下 hook 已複製但未註冊：{', '.join(missing)}", file=sys.stderr)
        return 1

    # 7. lock 檔：所有檔案寫完才寫；前面任何一步失敗（return 1）都不會留下 lock
    options = set((previous_lock or {}).get("options", [])) | {f"with-{n}" for n in optional}
    source = lockfile.source_info(ROOT, PACKAGED)
    lock = recorder.build(
        __version__,
        source,
        stack,
        options,
        managed_entries(settings, gitignore_sources(stack_dir)),
    )
    if lockfile.save(target, lock):
        print(f"  產生：{lockfile.LOCK_PATH}")
    else:
        print(f"  已是最新：{lockfile.LOCK_PATH}")
    if source["commit"] is None:
        print(
            "  注意：取不到 claude-starter 的來源 commit（不是從 git 安裝或 clone 執行），"
            "之後 update 將沒有合併基準",
            file=sys.stderr,
        )
    elif source["dirty"]:
        print(
            "  注意：claude-starter 的模板有未 commit 的修改，之後 update 不會用這個 commit 當合併基準",
            file=sys.stderr,
        )
    unknown = sorted(r for r, e in lock["files"].items() if e.get("origin") == lockfile.UNKNOWN)
    if unknown:
        print(
            f"  注意：舊專案沒有 lock，{len(unknown)} 個檔案與目前模板不同，"
            "無法判斷是否被修改（記為 unknown，update 時再反推）"
        )

    global_guard = globally_deployed(GUARD)
    if not global_guard:
        print(
            f"警告：這台電腦沒有部署全域的危險指令 guard（{GUARD}），專案只有 permission deny 補底。"
            "執行 claude-starter user install（每台電腦一次）",
            file=sys.stderr,
        )

    print("\n完成。接下來：")
    print(
        "  1. 編輯 CLAUDE.md、REVIEW.md、docs/guides/ai-coding-guidelines.md，替換 <...> 佔位內容"
    )
    print(
        "  2. 確認 REVIEW.md 的 review-scope 符合專案目錄；把 .github/CODEOWNERS 的 @<owner> 換成實際帳號"
    )
    print("  3. 在專案中啟動 claude，執行 /init 補充並人工審核")
    print("  4. 執行 /hooks 確認 hooks 已載入")
    if not global_guard:
        print(
            f"  4b. 危險指令 guard（{GUARD}）在全域層：執行 claude-starter user install 部署"
            "（每台電腦一次）"
        )
    print(
        "  5. GitHub：設定 branch ruleset（required checks：check、summary；多人協作時再勾 Require review from Code Owners），"
        "PR review 需在 repo secrets 設定 CLAUDE_CODE_OAUTH_TOKEN"
    )
    return 0


def main(argv=None) -> int:
    use_utf8_stdio()
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["update"]:
        from . import update  # update 依賴本模組，延後載入避免循環 import

        return update.main(argv[1:])
    if argv[:1] == ["doctor"]:
        from . import doctor  # 同上

        return doctor.main(argv[1:])
    if argv[:1] == ["user"]:
        from . import user  # 同上

        return user.main(argv[1:])
    parser = argparse.ArgumentParser(
        prog="claude-starter",
        description=(
            "將 Claude Code 協作開發模板套用到專案；更新既有專案用 `claude-starter update`，"
            "部署全域設定用 `claude-starter user diff|install`，檢查狀態用 `claude-starter doctor`"
        ),
    )
    parser.add_argument(
        "--stack", default=DEFAULT_STACK, help=f"技術棧名稱（預設 {DEFAULT_STACK}）"
    )
    parser.add_argument("--target", default=".", help="目標專案路徑（預設為目前所在資料夾）")
    parser.add_argument(
        "--force",
        action="store_true",
        help="覆蓋已存在的檔案（.claude/settings.json 一律合併，不會覆蓋）",
    )
    parser.add_argument("--list", action="store_true", help="列出可用技術棧")
    parser.add_argument(
        "--with-notify",
        action="store_true",
        help="複製 notify.py 並註冊到 .claude/settings.local.json（不支援 Windows）",
    )
    parser.add_argument(
        "--with-bash-guard",
        action="store_true",
        help=f"複製 {GUARD} 並註冊到 .claude/settings.local.json（此專案的 /steward watch 將無法啟動；"
        "給無法部署全域層的機器）",
    )
    parser.add_argument(
        "--with-session-start",
        action="store_true",
        help=argparse.SUPPRESS,  # 已改為預設註冊，保留參數讓舊指令不會失敗
    )
    args = parser.parse_args(argv)
    if args.list:
        print_stacks()
        return 0
    if args.with_session_start:
        print("注意：session_start.py 已改為預設註冊，不再需要 --with-session-start")
    optional = [
        name
        for name, flag in (("notify", args.with_notify), ("bash-guard", args.with_bash_guard))
        if flag
    ]
    return apply(args.stack, args.target, args.force, optional)


if __name__ == "__main__":
    sys.exit(main())
