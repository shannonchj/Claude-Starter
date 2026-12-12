"""block_dangerous_bash.py 的 git 指令解析（git_invocations 等）單元測試。

以 importlib 載入 hook 檔案，只呼叫純函式，不執行任何被測命令。
"""

import importlib.util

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
    ],
)
def test_finds_commit_after_prefixes_and_separators(command):
    assert "commit" in [c[0] for c in calls(command)]


@pytest.mark.parametrize(
    "command",
    [
        'echo "git commit"',
        "echo git commit",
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


def test_unclosed_heredoc_strips_to_end():
    assert calls("cat <<EOF\ngit commit") == []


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
