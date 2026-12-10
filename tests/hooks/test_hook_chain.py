"""One process runs a tool call's PreToolUse hooks in order and answers as the strictest of them would."""

import json
import os
import sys
import textwrap
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from tests.runtime import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "agents/hooks/lib"))
import hook_chain
from hook_chain import Outcome

ASK = json.dumps({"hookSpecificOutput": {"permissionDecision": "ask", "permissionDecisionReason": "review"}})
JSON_DENY = json.dumps({"hookSpecificOutput": {"permissionDecision": "deny", "permissionDecisionReason": "no"}})


def outcomes(*items: Outcome, ran: list[Outcome] | None = None) -> Iterator[Outcome]:
    for item in items:
        if ran is not None:
            ran.append(item)
        yield item


def script(tmp_path: Path, name: str, source: str) -> Path:
    """A hook with the managed hooks' shebang, which the chain runs in its own process."""
    path = tmp_path / name
    path.write_text(hook_chain.MANAGED_SHEBANG + "\n" + textwrap.dedent(source))
    return path


@pytest.mark.parametrize(
    "denial",
    [
        Outcome(2, "", "BLOCKED: forbidden\n"),
        Outcome(0, JSON_DENY + "\n", ""),
        Outcome(0, json.dumps({"decision": "block", "reason": "no"}) + "\n", ""),
        Outcome(0, json.dumps({"decision": "deny", "reason": "no"}) + "\n", ""),
    ],
)
def test_the_first_denial_is_the_answer_and_later_hooks_do_not_run(denial: Outcome) -> None:
    ran: list[Outcome] = []
    later = Outcome(2, "", "BLOCKED: later\n")

    assert hook_chain.combine(outcomes(Outcome(0, "{}\n", ""), denial, later, ran=ran)) == denial
    assert later not in ran


def test_a_denial_outranks_an_earlier_review() -> None:
    denial = Outcome(2, "", "BLOCKED: forbidden\n")

    assert hook_chain.combine(outcomes(Outcome(0, ASK + "\n", ""), denial)) == denial


@pytest.mark.parametrize("status", [1, 3, -9])
def test_a_hook_that_fails_otherwise_denies(status: int) -> None:
    failed = Outcome(status, "", "Traceback\n")

    assert hook_chain.combine(outcomes(failed)).status == 2


def test_the_first_review_is_the_answer_when_nothing_denies() -> None:
    later_ask = json.dumps({"hookSpecificOutput": {"permissionDecision": "ask", "permissionDecisionReason": "later"}})

    result = hook_chain.combine(outcomes(Outcome(0, ASK + "\n", ""), Outcome(0, later_ask + "\n", "")))

    assert result.status == 0
    assert json.loads(result.stdout) == json.loads(ASK)


@pytest.mark.parametrize("review", [{"decision": "force_ask", "reason": "review"}, {"decision": "ask"}])
def test_a_review_outranks_an_allow_decision(review: dict) -> None:
    allow = Outcome(0, json.dumps({"decision": "allow"}) + "\n", "")

    result = hook_chain.combine(outcomes(allow, Outcome(0, json.dumps(review) + "\n", "")))

    assert json.loads(result.stdout) == review


def test_a_notice_from_an_allowing_hook_is_kept_beside_a_review() -> None:
    notice = Outcome(0, json.dumps({"systemMessage": "project rules ignored"}) + "\n", "")

    result = hook_chain.combine(outcomes(Outcome(0, ASK + "\n", ""), notice))

    assert json.loads(result.stdout) == {**json.loads(ASK), "systemMessage": "project rules ignored"}


def test_allowing_hooks_answer_with_their_merged_objects() -> None:
    result = hook_chain.combine(
        outcomes(Outcome(0, "{}\n", ""), Outcome(0, json.dumps({"systemMessage": "note"}) + "\n", ""))
    )

    assert result == Outcome(0, json.dumps({"systemMessage": "note"}, separators=(",", ":")) + "\n", "")


def test_allowing_hooks_that_print_nothing_answer_with_nothing() -> None:
    assert hook_chain.combine(outcomes(Outcome(0, "{}\n", ""), Outcome(0, "", ""))) == Outcome(0, "", "")


def test_no_hooks_allow() -> None:
    assert hook_chain.combine(outcomes()) == Outcome(0, "", "")


def test_a_python_hook_runs_in_this_process_with_its_arguments_and_stdin(tmp_path: Path) -> None:
    hook = script(
        tmp_path,
        "hook.py",
        """
        import json, os, sys
        payload = json.load(sys.stdin)
        print(json.dumps({"argv": sys.argv[1:], "tool": payload["tool_name"], "pid": os.getpid()}))
        print("note", file=sys.stderr)
        sys.exit(0)
        """,
    )

    result = hook_chain.run_hook([str(hook), "shell", "forbidden"], '{"tool_name": "Bash"}', 30)

    assert json.loads(result.stdout) == {"argv": ["shell", "forbidden"], "tool": "Bash", "pid": os.getpid()}
    assert result.stderr == "note\n"
    assert result.status == 0


def test_a_python_hook_reports_its_exit_status(tmp_path: Path) -> None:
    hook = script(tmp_path, "deny.py", "import sys\nprint('BLOCKED: no', file=sys.stderr)\nsys.exit(2)\n")

    assert hook_chain.run_hook([str(hook)], "{}", 30) == Outcome(2, "", "BLOCKED: no\n")


def test_a_python_hook_that_returns_without_exiting_succeeds(tmp_path: Path) -> None:
    hook = script(tmp_path, "quiet.py", "x = 1\n")

    assert hook_chain.run_hook([str(hook)], "{}", 30) == Outcome(0, "", "")


def test_a_python_hook_that_raises_denies_with_the_error(tmp_path: Path) -> None:
    hook = script(tmp_path, "crash.py", "raise RuntimeError('broken policy')\n")

    result = hook_chain.run_hook([str(hook)], "{}", 30)

    assert result.status == 2
    assert "RuntimeError: broken policy" in result.stderr


def test_a_python_hook_leaves_the_working_directory_arguments_and_import_path_as_they_were(tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    hook = script(
        tmp_path,
        "wander.py",
        f"""
        import os, sys
        os.chdir({str(elsewhere)!r})
        sys.path.insert(0, {str(elsewhere)!r})
        sys.exit(0)
        """,
    )
    before = (Path.cwd(), list(sys.argv), list(sys.path))

    hook_chain.run_hook([str(hook), "mode"], "{}", 30)

    assert (Path.cwd(), sys.argv, sys.path) == before


@pytest.mark.stateful
def test_a_hook_that_is_not_python_runs_as_a_process(tmp_path: Path) -> None:
    hook = tmp_path / "deny.sh"
    hook.write_text("#!/bin/sh\ncat >/dev/null\necho 'BLOCKED: shell' >&2\nexit 2\n")
    hook.chmod(0o700)

    assert hook_chain.run_hook([str(hook)], "{}", 30) == Outcome(2, "", "BLOCKED: shell\n")


@pytest.mark.stateful
def test_a_hook_that_cannot_start_denies(tmp_path: Path) -> None:
    result = hook_chain.run_hook([str(tmp_path / "missing")], "{}", 30)

    assert result.status == 2
    assert result.stderr.startswith("BLOCKED:")


@pytest.mark.parametrize(
    "stdout",
    [
        'checking policy\n{"decision": "block", "reason": "policy says no"}\n',
        '{"action": "block", "message": "policy says no"}\n',
    ],
)
def test_a_decision_line_after_diagnostics_still_denies_and_is_the_answer(stdout: str) -> None:
    denial = Outcome(0, stdout, "")

    result = hook_chain.combine(outcomes(denial))

    assert result.decision == "deny"
    assert json.loads(result.stdout) == json.loads(stdout.splitlines()[-1])


def test_a_python_hook_past_its_timeout_denies(tmp_path: Path) -> None:
    hook = script(tmp_path, "hang.py", "import time\ntime.sleep(30)\n")

    started = time.monotonic()
    result = hook_chain.run_hook([str(hook)], "{}", 0.2)

    assert time.monotonic() - started < 5
    assert result.status == 2
    assert "timed out" in result.stderr


def test_hooks_that_together_outlast_the_budget_deny(tmp_path: Path) -> None:
    hook = script(tmp_path, "slow.py", "import time\ntime.sleep(0.3)\n")
    hooks = [{"command": str(hook), "timeout": 30}] * 3

    result = hook_chain.run(hooks, "{}", budget=0.5)

    assert result.status == 2
    assert "timed out" in result.stderr


def test_a_hook_runs_and_answers_when_the_working_directory_was_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hook = script(tmp_path, "quiet.py", "x = 1\n")
    gone = tmp_path / "gone"
    gone.mkdir()
    monkeypatch.chdir(gone)
    gone.rmdir()

    assert hook_chain.run_hook([str(hook)], "{}", 30) == Outcome(0, "", "")


@pytest.mark.stateful
def test_a_python_hook_with_its_own_interpreter_runs_as_a_process_beside_its_modules(tmp_path: Path) -> None:
    (tmp_path / "helper.py").write_text("VERDICT = 'from the helper'\n")
    hook = tmp_path / "custom.py"
    hook.write_text(f"#!{sys.executable}\nimport os, helper\nprint(helper.VERDICT, os.getpid())\n")
    hook.chmod(0o700)

    result = hook_chain.run_hook([str(hook)], "{}", 30)

    assert result.status == 0, result.stderr
    *message, pid = result.stdout.split()
    assert message == ["from", "the", "helper"]
    assert int(pid) != os.getpid()
