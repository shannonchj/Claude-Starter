"""block_dangerous_bash.py 的 git 指令解析（git_invocations 等）單元測試。

以 importlib 載入 hook 檔案，只呼叫純函式，不執行任何被測命令。
"""

import importlib.util
import shlex

import pytest
from conftest import REPO

HOOK = REPO / "core" / ".claude" / "hooks" / "block_dangerous_bash.py"


def _load():
    spec = importlib.util.spec_from_file_location("block_dangerous_bash", HOOK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


hook = _load()


def calls(command):
    return [(c.subcommand, c.args, c.switches_repo) for c in hook.git_invocations(command)]


@pytest.mark.parametrize(
    "command, expected",
    [
        ("git commit -m x", [("commit", ["-m", "x"], False)]),
        ('"git" commit', [("commit", [], False)]),
        ("/usr/bin/git commit", [("commit", [], False)]),
        ("C:/Git/bin/GIT.EXE commit", [("commit", [], False)]),
        ('git -c user.name="a b" -P commit', [("commit", [], False)]),
        ("git --namespace foo commit", [("commit", [], False)]),
        ("git --no-pager log", [("log", [], False)]),
        ("git -C ../x commit", [("commit", [], True)]),
        ("git --git-dir /x/.git commit", [("commit", [], True)]),
        ("git --git-dir=/x/.git commit", [("commit", [], True)]),
        ("git --work-tree=/w status", [("status", [], True)]),
        ("git", [(None, [], False)]),
    ],
)
def test_parse_git(command, expected):
    assert calls(command) == expected


@pytest.mark.parametrize(
    "command",
    [
        "FOO=1 BAR=2 git commit",
        "sudo -u me git commit",
        "env -u X FOO=1 git commit",
        "nice -n 5 git commit",
        "command git commit",
        "time git commit",
        "if true; then git commit; fi",
        "! git commit",
        "{ git commit; }",
        "(git commit)",
        "echo $(git commit)",
        "echo `git commit`",
        "ls && git commit",
        "ls || git commit",
        "ls | git commit",
        "ls; git commit",
        "ls & git commit",
        "ls\ngit commit",
        "git \\\ncommit",
        # 任意前綴：不必逐一列舉
        "timeout 5 git commit",
        "timeout -s KILL 5 git commit",
        "xargs git commit",
        "xargs -I{} git commit",
        "setsid git commit",
        "ionice -c 3 git commit",
        "builtin git commit",
        # 字串參數當命令執行
        'bash -c "git commit"',
        "sh -lc 'git commit'",
        "bash -o pipefail -c 'ls && git commit'",
        "/bin/zsh -ec 'git commit'",
        "eval git commit",
        "eval 'git commit'",
        "bash -c \"sh -c 'git commit'\"",
        "xargs sh -c 'git commit'",
    ],
)
def test_finds_commit_after_prefixes_and_separators(command):
    assert "commit" in [c[0] for c in calls(command)]


def test_unquoted_mention_is_over_blocked():
    """任何位置的 git token 都算呼叫：未加引號的 `echo git commit` 也算（只會多擋）。"""
    assert "commit" in [c[0] for c in calls("echo git commit")]


def test_deep_nesting_raises():
    command = "git commit"
    for _ in range(hook.MAX_DEPTH + 1):
        command = "bash -c " + shlex.quote(command)
    with pytest.raises(hook.UnparsableCommand):
        hook.git_invocations(command)


@pytest.mark.parametrize(
    "command",
    [
        "bash script.sh",
        "bash -x script.sh",
        "sh -c",
    ],
)
def test_shell_without_c_string_is_not_parsed(command):
    assert calls(command) == []


@pytest.mark.parametrize(
    "command, args",
    [
        ("git commit -m x 2>&1 --no-verify", ["-m", "x", "--no-verify"]),
        ("git commit -m x >&2 -n", ["-m", "x", "-n"]),
        ("git commit -m x 2>&- -n", ["-m", "x", "-n"]),
        ("git commit -m x &>/dev/null -n", ["-m", "x", ">/dev/null", "-n"]),
        ("git commit -m x &>> log -n", ["-m", "x", ">>", "log", "-n"]),
    ],
)
def test_redirects_do_not_split_command(command, args):
    assert calls(command) == [("commit", args, False)]


@pytest.mark.parametrize(
    "command",
    [
        'echo "<<X"\ngit commit\nX',
        "echo '<<X'\ngit commit\nX",
        'echo "a\n<<X"\ngit commit\nX',
        "echo \\<<X\ngit commit\nX",
    ],
)
def test_quoted_heredoc_marker_does_not_hide_commands(command):
    assert "commit" in [c[0] for c in calls(command)]


@pytest.mark.parametrize(
    "command",
    [
        "ls /x/.git commit",
        "cat <<EOF\ngit commit\nEOF",
        "cat <<'EOF'\ngit commit\nEOF",
        'cat <<"EOF"\ngit commit\nEOF',
        "cat <<-EOF\n\tgit commit\n\tEOF",
        "cat <<A <<B\ngit commit\nA\ngit commit\nB",
        "grep x <<<'git commit'",
    ],
)
def test_no_commit_in_strings_or_heredocs(command):
    assert "commit" not in [c[0] for c in calls(command)]


def test_heredoc_body_with_apostrophe_parses():
    assert calls("git commit -F - <<'EOF'\nfeat: don't\nEOF\n") == [
        ("commit", ["-F", "-", "<<EOF"], False)
    ]


def test_commands_after_heredoc_are_seen():
    assert [c[0] for c in calls("cat <<EOF\nx\nEOF\ngit commit")] == ["commit"]


def test_unclosed_heredoc_is_kept():
    """沒有結束行時不確定是 heredoc：保留本文照常解析（多擋），不整段移除。"""
    assert "commit" in [c[0] for c in calls("cat <<EOF\ngit commit")]


def test_hash_is_not_a_comment():
    assert calls("git commit -m x#y --no-verify") == [
        ("commit", ["-m", "x#y", "--no-verify"], False)
    ]


@pytest.mark.parametrize("command", ['git commit -m "x', "git commit -m it's", "git commit \\"])
def test_unparsable_raises(command):
    with pytest.raises(hook.UnparsableCommand):
        hook.git_invocations(command)


@pytest.mark.parametrize(
    "args, expected",
    [
        (["-n"], True),
        (["-nm", "x"], True),
        (["-am", "x", "-n"], True),
        (["-m", "x", "-n"], True),
        (["--no-verify"], True),
        (["--no-ver"], True),
        (["--no-ve"], False),
        (["-m", "-n"], False),
        (["-mn"], False),
        (["-m", "fix -n flag"], False),
        (["--message", "-n"], False),
        (["--message=-n"], False),
        (["-F", "-n"], False),
        (["--", "-n"], False),
        (["-v", "--verify"], False),
        (["--amend", "--no-edit"], False),
        (["-S", "-n"], True),
        (["-Skey"], False),
        (["-Sjohn"], False),
        (["-uno"], False),
        (["-u", "-n"], True),
        (["-nuno"], True),
    ],
)
def test_commit_skips_hooks(args, expected):
    assert hook.commit_skips_hooks(args) is expected


@pytest.mark.parametrize(
    "args, expected",
    [
        (["--no-verify", "origin", "x"], True),
        (["origin", "x", "--no-verif"], True),
        (["-n", "origin", "x"], False),  # push -n 是 --dry-run
        (["origin", "--", "--no-verify"], False),
    ],
)
def test_push_skips_hooks(args, expected):
    assert hook.push_skips_hooks(args) is expected


@pytest.mark.parametrize(
    "command",
    [
        "bash -O extglob -c 'git commit'",
        "bash --rcfile f -c 'git commit'",
        "ssh host 'git commit'",
        "su -c 'git commit'",
        "unknown-tool --run 'git commit'",
        "python3 -c \"os.system('git commit')\"",
        'echo "$(git commit)"',
        'echo "x `git commit` y"',
        'grep x "$(git commit)"',
        'echo "git commit" | bash',
        'echo "git commit" | xargs -I{} sh -c {}',
        'printf "git commit" | source /dev/stdin',
    ],
)
def test_strings_that_may_run_are_parsed(command):
    assert "commit" in [c[0] for c in calls(command)]


@pytest.mark.parametrize(
    "command",
    [
        'echo "git commit"',
        'printf "%s" "git commit"',
        'grep -rn "git commit" .',
        'rg "git commit" docs',
        'gh pr create --body "git commit"',
        'git log --grep "git commit"',
        'cat "git commit notes.md"',
        "echo 'git commit' > notes.txt",
    ],
)
def test_strings_mentioning_git_are_parsed_for_every_program(command):
    """沒有「參數不會被執行」的例外清單：任何程式的字串提到 git 指令都解析（多擋）。"""
    assert "commit" in [c[0] for c in calls(command)]


def test_strings_without_git_are_not_parsed():
    assert calls("unknown-tool --run 'ls && pwd'") == []


@pytest.mark.parametrize(
    "command",
    [
        "git -c alias.commit=log commit",
        "git -c alias.ci='commit -n' ci",
        "git -c ALIAS.ci=commit ci",
        "git --config-env=alias.ci=X ci",
        "git --config-env alias.ci=X ci",
        "git -c alias.x='!true' status",
    ],
)
def test_alias_defined_in_command_is_detected(command):
    """不模擬 git 的 alias 解析（內建指令不可被覆蓋、alias 鏈……），只偵測有沒有定義。"""
    call = hook.git_invocations(command)[0]
    assert hook.defines_alias(call)
    assert hook.may_commit(call)


def test_alias_subcommand_is_not_rewritten():
    call = hook.git_invocations("git -c alias.commit=log commit -n")[0]
    assert (call.subcommand, call.args) == ("commit", ["-n"])


@pytest.mark.parametrize(
    "command, expected",
    [
        ("git -c core.hooksPath=/dev/null commit -m x", True),
        ("git -c core.hookspath=x push origin y", True),
        ("git --config-env=core.hooksPath=H commit", True),
        ("git --config-env core.hooksPath=H commit", True),
        ("git -c core.hooksPath=/dev/null fetch origin main", False),
        ("git -c core.editor=vim commit", False),
    ],
)
def test_hooks_path_override(command, expected):
    assert any(hook.skips_hooks(c) for c in hook.git_invocations(command)) is expected


@pytest.mark.parametrize(
    "command",
    [
        "git rebase -x 'git commit' main",
        "git submodule foreach 'git commit'",
        "git bisect run sh -c 'git commit'",
        'echo "git commit" | fish',
        ". <(echo 'git commit')",
        "bash -c \"g'i't commit\"",
        'bash -c "g\\"\\"it commit"',
    ],
)
def test_strings_run_by_git_or_pipes_are_parsed(command):
    assert "commit" in [c[0] for c in calls(command)]


def test_plain_git_token_is_not_reparsed():
    """不含空白或分界字元的 token 不遞迴（避免同一個 token 無限遞迴到 MAX_DEPTH）。"""
    assert calls("ls git") == [(None, [], False)]


@pytest.mark.parametrize(
    "command",
    [
        # 不確定是 heredoc 時保留本文：後面的指令不會被藏住
        "echo $((1<<X))\ngit commit\nX",
        "(( y = 1<<X ))\ngit commit\nX",
        "echo $[1<<X]\ngit commit\nX",
        "ls # <<X\ngit commit\nX",
        'echo "$(echo "<<X")"\ngit commit\nX',
        "echo `echo <<X`\ngit commit\nX",
        'cat <<E"O"F\nx\nEOF\ngit commit\nE',
        "cat <<\\EOF\nx\nEOF\ngit commit\nE",
    ],
)
def test_uncertain_heredoc_does_not_hide_commands(command):
    assert "commit" in [c[0] for c in calls(command)]


def test_ansi_c_quote_hiding_heredoc_marker_fails_closed():
    """$'\\'' 內的跳脫引號：<<X 在引號內，不當 heredoc；shlex 無法解析時丟出例外（hook 阻擋）。"""
    with pytest.raises(hook.UnparsableCommand):
        hook.git_invocations("echo $'\\' <<X'\ngit commit -n\nX")


@pytest.mark.parametrize(
    "command",
    [
        "git commit -F - <<'EOF'\nmsg\nEOF",
        "cat <<EOF > out.txt\ngit commit\nEOF",
        "cat <<EOF | grep x\ngit commit\nEOF",
        "python3 - <<'PY'\nprint(\"don't git commit\")\nPY",
        "cat <<-EOF\n\tgit commit\n\tEOF",
    ],
)
def test_certain_heredoc_body_is_removed(command):
    expected = 1 if command.startswith("git ") else 0
    assert [c[0] for c in calls(command)].count("commit") == expected


def test_quote_inside_comment_fails_closed():
    """註解裡的 << 不當 heredoc；shlex 不處理註解，`it's` 讓它無法解析（hook 阻擋）。"""
    with pytest.raises(hook.UnparsableCommand):
        hook.git_invocations("ls #it's <<X\ngit commit\nX")


@pytest.mark.parametrize(
    "command",
    [
        "git --attr-source HEAD commit -n",
        "git --unknown-opt value commit -n",
        "git log --grep commit -n 3",  # 多擋：任何位置的 commit 都檢查
    ],
)
def test_commit_token_anywhere_is_checked(command):
    assert any(hook.skips_hooks(c) for c in hook.git_invocations(command))


@pytest.mark.parametrize(
    "command",
    [
        "git -c include.path=/tmp/h commit -m x",
        "git -c includeIf.onbranch:main.path=/tmp/h push origin x",
        "git -c core.hooksPath=/dev/null commit -m x",
        "git -c commit.template=x commit -m x",
        "git --config-env=core.hooksPath=H commit",
        "GIT_CONFIG_PARAMETERS=\"'core.hooksPath'='/dev/null'\" git commit -m x",
        "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=/dev/null git commit",
        "GIT_CONFIG_GLOBAL=/tmp/g git push origin x",
        "export GIT_DIR=/x; git commit -m x",
        "GIT_WORK_TREE=/w git commit -m x",
        "GIT_CONFIG_PARAMETERS=x bash -c 'git push origin y'",
        "env GIT_CONFIG_NOSYSTEM=1 git commit -m x",
    ],
)
def test_unverifiable_config_on_commit_or_push(command):
    assert any(hook.unverifiable_config(c) for c in hook.git_invocations(command))


@pytest.mark.parametrize(
    "command",
    [
        "git -c user.name=x -c user.email=y commit -m x",
        "git -c commit.gpgsign=false commit -m x",
        "git -c color.ui=never -c core.pager=cat push origin x",
        "git -c core.editor=vim -c core.quotepath=off commit",
        "GIT_EDITOR=true GIT_AUTHOR_NAME=x GIT_COMMITTER_DATE=now git commit -m x",
        "GIT_TERMINAL_PROMPT=0 git push origin x",
        "git -c core.hooksPath=/dev/null fetch origin main",
        "GIT_DIR=/x git status",
    ],
)
def test_safe_config_is_allowed(command):
    assert not any(hook.unverifiable_config(c) for c in hook.git_invocations(command))
