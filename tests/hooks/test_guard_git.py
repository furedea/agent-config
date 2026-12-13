"""Git safety contracts inspect text without executing the submitted commands."""

import json
from pathlib import Path

import pytest
from pytest_mock import MockerFixture
from tests.runtime import CliRunner, load_script_module

guard = load_script_module("agents/hooks/guard_git.py", "guard_git")
pytestmark = pytest.mark.usefixtures("isolated_project")


@pytest.mark.stateful
@pytest.mark.parametrize(
    "command,status,fragments",
    [
        pytest.param("git push origin feature/foo", 0, [], id="allows push to feature branch"),
        pytest.param(
            "git push -u origin feature/foo",
            2,
            ["push without --set-upstream"],
            id="redirects -u to a push that leaves .git/config alone",
        ),
        pytest.param(
            "git push --set-upstream origin feature/bar",
            2,
            ["push without --set-upstream"],
            id="redirects --set-upstream",
        ),
        pytest.param("git commit -S -m feat", 2, ["unsigned"], id="redirects signed commits to unsigned ones"),
        pytest.param("git commit --gpg-sign=ABC -m feat", 2, ["unsigned"], id="redirects --gpg-sign"),
        pytest.param("git tag -s v1.0.0 -m v1", 2, ["unsigned"], id="redirects signed tags"),
        pytest.param('git commit -m "Use -S to sign"', 0, [], id="leaves a message that mentions -S alone"),
        pytest.param("git commit --no-gpg-sign -m feat", 0, [], id="allows an explicit unsigned commit"),
        pytest.param("git commit -SKEY -m feat", 2, ["unsigned"], id="redirects a signed commit with a key"),
        pytest.param("git commit --gpg-sig -m feat", 2, ["unsigned"], id="redirects an abbreviated --gpg-sign"),
        pytest.param("git -c commit.gpgsign=true commit -m feat", 2, ["unsigned"], id="redirects commit.gpgsign=true"),
        pytest.param("git -c commit.gpgsign=false commit -m feat", 0, [], id="allows commit.gpgsign=false"),
        pytest.param("git rebase -i origin/main", 2, ["interactive rebase"], id="blocks interactive rebase"),
        pytest.param(
            "git rebase --interactive origin/main", 2, ["interactive rebase"], id="blocks --interactive rebase"
        ),
        pytest.param("git rebase --onto origin/main feature/foo", 0, [], id="allows a non-interactive rebase"),
        pytest.param("git commit -F .git/COMMIT_MSG", 2, ["heredoc"], id="blocks a commit message file"),
        pytest.param("git commit --file=.git/COMMIT_MSG", 2, ["heredoc"], id="blocks --file=<path>"),
        pytest.param("git commit -F - <<'EOF'\nfeat: subject\nEOF", 0, [], id="allows a commit message from stdin"),
        pytest.param(
            "git commit -m \"$(cat <<'EOF'\nfeat: subject\nEOF\n)\"",
            0,
            [],
            id="allows a commit message built by a quoted heredoc",
        ),
        pytest.param('git commit "-S" -m feat', 2, ["unsigned"], id="redirects a quoted signing flag"),
        pytest.param("env git commit -F msg.txt", 2, ["heredoc"], id="blocks a message file behind env"),
        pytest.param(
            "bash -c 'git rebase -i origin/main'", 2, ["interactive rebase"], id="blocks rebase -i in a shell"
        ),
        pytest.param("git pull origin main", 0, [], id="allows git pull (not governed)"),
        pytest.param("gh pr merge 42 --squash", 0, [], id="allows gh pr merge without --admin"),
        pytest.param("gh pr merge 42 --rebase", 0, [], id="allows gh pr merge with rebase"),
        pytest.param("ls -la", 0, [], id="passes through ls"),
        pytest.param("git status", 0, [], id="passes through git status"),
        pytest.param("git reset --har", 2, ["reset"], id="blocks an abbreviated --hard"),
        pytest.param("git push --force origin feature/foo", 2, ["force-push flag"], id="blocks --force"),
        pytest.param("git push -f origin feature/foo", 2, [], id="blocks -f short flag"),
        pytest.param(
            "env git push --force origin feature/foo", 2, ["wrapper"], id="blocks env wrapper around --force"
        ),
        pytest.param(
            "/usr/bin/time -p git push --force origin feature/foo", 2, [], id="blocks time wrapper around --force"
        ),
        pytest.param("time git push --force origin feature/foo", 2, [], id="blocks time keyword around --force"),
        pytest.param(
            "timeout 30 git push --force origin feature/foo", 2, [], id="blocks timeout wrapper around --force"
        ),
        pytest.param(
            "echo feature/foo | xargs git push --force origin", 2, [], id="blocks xargs wrapper around --force"
        ),
        pytest.param("exec git push --force origin feature/foo", 2, [], id="blocks exec wrapper around --force"),
        pytest.param("nohup git push --force origin feature/foo", 2, [], id="blocks nohup wrapper around --force"),
        pytest.param("nice -n 5 git push --force origin feature/foo", 2, [], id="blocks nice wrapper around --force"),
        pytest.param("sudo git reset --hard", 2, [], id="blocks sudo wrapper around --hard"),
        pytest.param("sudo -u root git push --force origin feature/foo", 2, [], id="blocks sudo -u around --force"),
        pytest.param("sudo FOO=1 git reset --hard", 2, [], id="blocks sudo with an assignment around --hard"),
        pytest.param("sudo git status", 0, [], id="allows sudo around a read-only command"),
        pytest.param("env -u XDG_CONFIG_HOME git status", 0, [], id="allows env wrapper around a read-only command"),
        pytest.param("command -v git", 0, [], id="allows command lookups"),
        pytest.param(
            "git push --force-with-lease origin feature/foo",
            2,
            [],
            id="blocks --force-with-lease without --force-if-includes",
        ),
        pytest.param(
            "git push --force-with-lease=origin/foo origin feature/foo",
            2,
            [],
            id="blocks --force-with-lease with value",
        ),
        pytest.param(
            "git push --force-with-lease --force-if-includes origin feature/foo",
            0,
            [],
            id="allows leased force pushes that include the remote tip",
        ),
        pytest.param(
            "git push --force-with-lease --force-if-includes origin main",
            2,
            ["main"],
            id="blocks leased force pushes to protected branches",
        ),
        pytest.param(
            "git push --force --force-if-includes origin feature/foo",
            2,
            [],
            id="blocks bare --force even with --force-if-includes",
        ),
        pytest.param("git push origin +feature/foo", 2, ["refspec"], id="blocks +refspec"),
        pytest.param("git push origin +feature/foo:main", 2, [], id="blocks +src:dst refspec"),
        pytest.param("git push origin main", 2, ["main"], id="blocks explicit origin main"),
        pytest.param("git push origin master", 2, ["master"], id="blocks explicit origin master"),
        pytest.param("git push origin HEAD:main", 2, [], id="blocks HEAD:main refspec"),
        pytest.param("git push origin HEAD:refs/heads/main", 2, [], id="blocks HEAD:refs/heads/main refspec"),
        pytest.param("git push origin feature/foo:main", 2, [], id="blocks src:main refspec"),
        pytest.param(
            "git push origin refs/heads/feature/foo:refs/heads/main", 2, [], id="blocks src:refs/heads/main refspec"
        ),
        pytest.param("git push -u origin feature/foo main", 2, [], id="blocks multi-refspec with main included"),
        pytest.param("gh pr merge 42 --admin", 2, ["admin"], id="blocks gh pr merge --admin (trailing)"),
        pytest.param("gh pr merge --admin 42", 2, [], id="blocks gh pr merge with --admin in middle"),
        pytest.param("cd /tmp && git push origin main", 2, [], id="blocks push to main after cd (&&)"),
        pytest.param("foo | git push --force origin feature/foo", 2, [], id="blocks --force in piped segment"),
        pytest.param("git status; git push origin main", 2, [], id="blocks push to main after semicolon"),
        pytest.param("ls | cat", 0, [], id="allows pipe with no destructive segment"),
        pytest.param('bash -c "git push --force origin main"', 2, ["wrapper"], id="blocks bash -c with --force"),
        pytest.param('sh -c "git push origin main"', 2, [], id="blocks sh -c with main push"),
        pytest.param('/bin/bash -c "git push --force"', 2, [], id="blocks /bin/bash -c with --force"),
        pytest.param('eval "git push --force origin main"', 2, [], id="blocks eval with --force"),
        pytest.param('zsh -c "gh pr merge 42 --admin"', 2, [], id="blocks zsh -c with admin merge"),
        pytest.param('bash -c "ls -la"', 0, [], id="allows bash -c with ls"),
        pytest.param(
            "git push --force origin feature/foo",
            2,
            ["Segment:", "git push --force origin feature/foo"],
            id="blocked force-push message includes the offending segment",
        ),
        pytest.param("git rm foo.py", 0, [], id="allows git rm (HEAD can restore the file)"),
        pytest.param("git rm --cached foo.py", 0, [], id="allows git rm --cached"),
        pytest.param("git rm -r dir/", 0, [], id="allows git rm -r"),
        pytest.param("git rm -f foo.py", 2, [], id="blocks git rm -f (discards local modifications)"),
        pytest.param("git mv -f a.py b.py", 2, [], id="blocks git mv -f (overwrites the target)"),
        pytest.param("git clean -fd", 2, [], id="blocks git clean -fd"),
        pytest.param("git clean -n", 2, [], id="blocks git clean -n (dry-run also blocked for symmetry)"),
        pytest.param("git stash drop", 0, [], id="leaves git stash drop to the ask rule"),
        pytest.param("git stash clear", 0, [], id="leaves git stash clear to the ask rule"),
        pytest.param("git branch -D feature/foo", 2, [], id="blocks git branch -D"),
        pytest.param("git branch -d feature/foo", 0, [], id="allows git branch -d (safe delete)"),
        pytest.param("git worktree remove ../foo", 0, [], id="allows git worktree remove (refuses dirty trees)"),
        pytest.param("git worktree remove --force ../foo", 2, [], id="blocks git worktree remove --force"),
        pytest.param("git worktree remove -f ../foo", 2, [], id="blocks git worktree remove -f"),
        pytest.param("git worktree prune", 0, [], id="allows git worktree prune"),
        pytest.param("git worktree move ../old ../new", 2, [], id="blocks git worktree move"),
        pytest.param("git worktree repair", 2, [], id="blocks git worktree repair"),
        pytest.param("git worktree list", 0, [], id="allows git worktree list"),
        pytest.param("git filter-branch --env-filter foo HEAD", 2, [], id="blocks git filter-branch"),
        pytest.param("git filter-repo --invert-paths --path foo", 2, [], id="blocks git filter-repo"),
        pytest.param("git replace abc def", 2, [], id="blocks git replace"),
        pytest.param("git reflog delete refs/heads/foo@{0}", 2, [], id="blocks git reflog delete"),
        pytest.param("git reflog expire --expire=now --all", 2, [], id="blocks git reflog expire"),
        pytest.param("git reflog", 0, [], id="allows git reflog (default subcommand show)"),
        pytest.param("git symbolic-ref --delete HEAD", 2, [], id="blocks git symbolic-ref --delete HEAD"),
        pytest.param("git symbolic-ref -d HEAD", 2, [], id="blocks git symbolic-ref -d HEAD"),
        pytest.param("git symbolic-ref HEAD", 0, [], id="allows git symbolic-ref HEAD (read)"),
        pytest.param("git gc --prune=now", 2, [], id="blocks git gc --prune=now"),
        pytest.param("git gc --prune now", 2, [], id="blocks git gc --prune now (separate token)"),
        pytest.param("git gc", 0, [], id="allows plain git gc"),
        pytest.param("git reset --hard HEAD", 2, [], id="blocks git reset --hard"),
        pytest.param("git reset HEAD~1 --hard", 2, [], id="blocks git reset HEAD~1 --hard (flag at end)"),
        pytest.param("git reset --keep HEAD~1", 2, [], id="blocks git reset --keep"),
        pytest.param("git reset --merge", 2, [], id="blocks git reset --merge"),
        pytest.param("git reset --soft HEAD~1", 0, [], id="allows git reset --soft"),
        pytest.param("git reset --mixed HEAD~1", 0, [], id="allows git reset --mixed"),
        pytest.param("git reset HEAD foo.py", 0, [], id="allows git reset HEAD <file> (default --mixed unstage)"),
        pytest.param("git checkout -- foo.py", 2, [], id="blocks git checkout -- foo.py"),
        pytest.param("git checkout .", 2, [], id="blocks git checkout ."),
        pytest.param("git checkout -f main", 2, [], id="blocks git checkout -f main"),
        pytest.param("git checkout --force main", 2, [], id="blocks git checkout --force main"),
        pytest.param("git checkout -B existing", 2, [], id="blocks git checkout -B existing"),
        pytest.param("git checkout main", 0, [], id="allows plain git checkout main"),
        pytest.param("git checkout -b new", 0, [], id="allows git checkout -b new"),
        pytest.param("git restore foo.py", 2, [], id="blocks git restore foo.py"),
        pytest.param("git restore --staged foo.py", 0, [], id="allows git restore --staged foo.py"),
        pytest.param(
            "git restore --staged --worktree foo.py", 2, [], id="blocks git restore --staged --worktree foo.py"
        ),
        pytest.param("git restore --source HEAD~1 foo.py", 2, [], id="blocks git restore --source HEAD~1 foo.py"),
        pytest.param("git switch --discard-changes main", 2, [], id="blocks git switch --discard-changes main"),
        pytest.param("git switch -f main", 2, [], id="blocks git switch -f main"),
        pytest.param("git switch --force main", 2, [], id="blocks git switch --force main"),
        pytest.param("git switch -C feature/foo", 2, [], id="blocks git switch -C feature/foo"),
        pytest.param("git switch main", 0, [], id="allows plain git switch"),
        pytest.param("git switch -c feature/foo", 0, [], id="allows git switch -c new"),
        pytest.param("git update-ref -d refs/heads/foo", 2, [], id="blocks git update-ref -d refs/heads/foo"),
        pytest.param(
            "git update-ref --no-deref -d refs/heads/foo",
            2,
            [],
            id="blocks git update-ref --no-deref -d refs/heads/foo (flag interleaved)",
        ),
        pytest.param(
            "git update-ref refs/heads/foo abc123",
            0,
            [],
            id="allows git update-ref refs/heads/foo SHA (non-delete write)",
        ),
        pytest.param('bash -c "git rm -f foo.py"', 2, [], id="blocks bash -c with git rm -f"),
        pytest.param("cd /tmp && git clean -fd", 2, [], id="blocks chained git clean"),
        pytest.param("git status; git reset --hard HEAD", 2, [], id="blocks chained git reset --hard"),
        pytest.param('bash -c "git update-ref -d refs/heads/foo"', 2, [], id="blocks bash -c with git update-ref -d"),
        pytest.param("cd /tmp && git checkout -- foo.py", 2, [], id="blocks chained git checkout -- after cd"),
        pytest.param("", 0, [], id="empty command"),
        pytest.param('bash -c "echo hello"', 0, [], id="benign wrapped echo"),
    ],
)
def test_dangerous_git_contract(
    capsys: pytest.CaptureFixture[str], command: str, status: int, fragments: list[str]
) -> None:
    assert guard.check({"tool_input": {"command": command}}) == status
    captured = capsys.readouterr()
    assert captured.out == ""
    for fragment in fragments:
        assert fragment in captured.err


@pytest.mark.stateful
@pytest.mark.parametrize(
    "command",
    [
        'git push origin "$BRANCH"',
        "git push $FLAGS origin topic",
        "git -C $W push",
        "git -C $W push origin HEAD",
        "git reset --hard $(git rev-parse HEAD)",
        "git reset $MODE HEAD~1",
        "git -C $W branch $FLAG topic",
        "git -C $W worktree remove $TREE",
        "git worktree $ACTION ../topic",
        "./bin/[ab]* push",
        "git $SUBCOMMAND",
        "gh pr merge $NUMBER",
        "gh $COMMAND list",
        "$GIT push --force origin main",
        "d=$TMPDIR/x; $d/tool --version",
        "f(){ git reset $MODE HEAD~1; }; f",
        "f(){ git reset --hard; }",
    ],
)
def test_run_time_words_that_can_change_the_verdict_are_left_to_the_user(command: str) -> None:
    verdict = guard.decide({"tool_input": {"command": command}})
    assert verdict.decision == "ask"
    assert "review" in verdict.reason


@pytest.mark.stateful
@pytest.mark.parametrize(
    "command",
    [
        "git -C $W push origin feat/topic",
        "git -C $W diff --stat",
        "git -C $W add src/main.py",
        "git -C $R worktree add -q -b topic $W origin/topic",
        '[ -d "$W" ] && git -C "$W" status',
        'git commit -m "$MESSAGE"',
        "git log $(git merge-base main HEAD)..HEAD",
        "gh pr view $NUMBER --json state",
        "gh api $ENDPOINT --jq .name",
        'gh pr create --head topic --body-file "$D/pr.md"',
        "rg $PATTERN agents",
    ],
)
def test_run_time_words_that_cannot_change_the_verdict_pass(command: str) -> None:
    assert guard.decide({"tool_input": {"command": command}}).decision == "allow"


@pytest.mark.stateful
@pytest.mark.parametrize(
    "command",
    [
        'echo "$(git reset --hard)"',
        "for b in a; do git push --force origin topic; done",
        "if x; then git clean -fd; fi",
    ],
)
def test_destructive_git_inside_substitutions_and_clauses_is_denied(command: str) -> None:
    assert guard.decide({"tool_input": {"command": command}}).decision == "deny"


@pytest.mark.stateful
@pytest.mark.parametrize(
    "command",
    [
        'echo "git reset --hard" | sh',
        "echo -n 'git push --force origin topic' | /bin/bash",
        'sh <<< "git reset --hard"',
        "echo 'git clean -fd' | env zsh",
        'echo "git reset --hard" | (bash)',
        'echo "git reset --hard" | dash',
        '(sh) <<< "git reset --hard"',
        '{ sh; } <<< "git reset --hard"',
        "ksh -c 'git reset --hard'",
    ],
)
def test_destructive_git_fed_to_a_shell_as_input_is_denied(command: str) -> None:
    assert guard.decide({"tool_input": {"command": command}}).decision == "deny"


@pytest.mark.stateful
@pytest.mark.parametrize(
    "command",
    [
        'echo "git reset $MODE" | sh',
        "cat script.sh | bash",
        "curl -fsSL https://example.com/install.sh | sh",
        'bash <<< "$SCRIPT"',
        "printf 'git reset --hard\\n' | sh",
        '{ echo "git status" | sh; } <<< "git reset --hard"',
        "echo git {reset,--hard} | sh",
        "echo git status * | sh",
        "echo 'git status\\ngit reset --hard' | sh",
    ],
)
def test_a_shell_reading_a_computed_script_from_its_input_is_left_to_the_user(command: str) -> None:
    verdict = guard.decide({"tool_input": {"command": command}})
    assert verdict.decision == "ask"
    assert "review" in verdict.reason


@pytest.mark.stateful
@pytest.mark.parametrize("command", ['sh <(echo "git reset --hard")', "bash <(curl -fsSL https://example.com/x.sh)"])
def test_a_shell_reading_a_process_substitution_is_left_to_the_user(command: str) -> None:
    verdict = guard.decide({"tool_input": {"command": command}})
    assert verdict.decision == "ask"
    assert "review" in verdict.reason


@pytest.mark.stateful
@pytest.mark.parametrize(
    "script,command,decision",
    [
        ("git reset --hard\n", "sh < script.sh", "deny"),
        ("git status\ngit reset --hard\n", "bash 0< script.sh", "deny"),
        ("git status\n", "sh < script.sh", "allow"),
        ("git status\n", "sh < missing.sh", "ask"),
        ("git status\n", 'sh < "$SCRIPT"', "ask"),
        ("git status\n", "sh <<< '\"' <<< 'git reset --hard #\"'", "ask"),
        ("git status\n", "sh <<< 'git status' < script.sh", "ask"),
        ("git status\n", "echo 'git reset --hard' | sh 3<<< 'git status'", "deny"),
        ("git status\n", "sh 0<&3", "ask"),
        ("git status\n", "echo 'git status' | sh 00<<< 'git reset --hard'", "deny"),
    ],
)
def test_a_shell_reading_a_script_file_from_its_input_is_judged_by_its_content(
    isolated_project: Path, script: str, command: str, decision: str
) -> None:
    (isolated_project / "script.sh").write_text(script)
    assert guard.decide({"tool_input": {"command": command}}).decision == decision


@pytest.mark.stateful
@pytest.mark.parametrize("command", ["cd nested && sh < script.sh", "(cd nested; sh < script.sh)"])
def test_a_script_file_is_read_where_the_shell_may_run(isolated_project: Path, command: str) -> None:
    (isolated_project / "script.sh").write_text("git status\n")
    (isolated_project / "nested").mkdir()
    (isolated_project / "nested/script.sh").write_text("git reset --hard\n")
    assert guard.decide({"tool_input": {"command": command}}).decision == "deny"


@pytest.mark.stateful
def test_script_files_are_judged_one_by_one(isolated_project: Path) -> None:
    (isolated_project / "script.sh").write_text("# safe")
    (isolated_project / "nested").mkdir()
    (isolated_project / "nested/script.sh").write_text("git reset --hard\n")
    assert guard.decide({"tool_input": {"command": "cd nested && sh < script.sh"}}).decision == "deny"


@pytest.mark.stateful
@pytest.mark.parametrize("command", ['echo "git status" | sh', 'bash <<< "git log -1"', "echo hello | wc -l"])
def test_harmless_scripts_fed_to_a_shell_pass(command: str) -> None:
    assert guard.decide({"tool_input": {"command": command}}).decision == "allow"


@pytest.mark.stateful
def test_escalations_report_an_ask_decision_instead_of_an_exit_status(capsys: pytest.CaptureFixture[str]) -> None:
    assert guard.check({"tool_input": {"command": 'git push origin "$BRANCH"'}}) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert json.loads(captured.out)["hookSpecificOutput"]["permissionDecision"] == "ask"


@pytest.mark.stateful
@pytest.mark.parametrize(
    "command,decision",
    [
        ("git reset --hard; git push origin $BRANCH", "deny"),
        ("git push origin $BRANCH; git reset --hard", "ask"),
    ],
)
def test_the_first_objectionable_segment_decides(command: str, decision: str) -> None:
    assert guard.decide({"tool_input": {"command": command}}).decision == decision


@pytest.mark.stateful
@pytest.mark.parametrize("command", ["echo $'\\x41'", 'git push origin "$BRANCH"'])
def test_escalations_are_recorded_with_their_session_and_payload(mocker: MockerFixture, command: str) -> None:
    escalated = mocker.patch.object(guard.audit_log, "escalated")
    payload = {"tool_input": {"command": command}, "session_id": "s1"}
    assert guard.decide(payload).decision == "ask"
    escalated.assert_called_once_with(
        guard.audit_log.Refusal("Bash", guard.RULE, "s1", payload=payload, detail="syntax")
    )


@pytest.mark.stateful
def test_wrapped_denials_name_the_wrapper_and_segment(mocker: MockerFixture) -> None:
    blocked = mocker.patch.object(guard.audit_log, "blocked")
    command = "env git push --force origin topic"
    payload = {"tool_input": {"command": command}, "session_id": "s2"}
    verdict = guard.decide(payload)
    assert verdict.decision == "deny"
    assert verdict.reason.startswith(
        "BLOCKED: shell wrapper contains force-push flag detected.\n\nSegment: git push --force origin topic"
    )
    blocked.assert_called_once_with(guard.audit_log.Refusal("Bash", guard.RULE, "s2", payload=payload))


def test_a_non_object_payload_is_denied_and_recorded_without_context(mocker: MockerFixture) -> None:
    blocked = mocker.patch.object(guard.audit_log, "blocked")
    verdict = guard.decide(["git", "status"])
    assert verdict.decision == "deny"
    blocked.assert_called_once_with(guard.audit_log.Refusal("Bash", guard.RULE, "", payload=None))


@pytest.mark.stateful
def test_implicit_push_target_is_read_in_the_payload_directory(
    run_cli: CliRunner, git_project: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    payload = {"cwd": str(git_project), "tool_input": {"command": "git push origin"}}
    result = run_cli("agents/hooks/guard_git.py", payload=payload, cwd=elsewhere)
    assert result.returncode == 2
    assert "push target is" in result.stderr
