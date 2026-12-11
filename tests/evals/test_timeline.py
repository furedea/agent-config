"""The timeline orders file changes and test runs, so grading can tell whether Red or Green came before production."""

import json

import pytest
from evals.transcript import ToolCall

from evals import timeline

INITIAL = {"src/money.py": "m0", "tests/test_money.py": "t0"}


def call(tool_use_id: str, command: str = "", output: str = "", *, is_error: bool = False) -> ToolCall:
    name = "Bash" if command else "Edit"
    return ToolCall(tool_use_id, name, {"command": command} if command else {}, is_error, output)


def snapshot(tool_use_id: str, changes: dict[str, str] | None = None) -> str:
    return json.dumps({"tool_use_id": tool_use_id, "files": INITIAL | (changes or {})})


def build(calls: list[ToolCall], snapshots: list[str]) -> timeline.Timeline:
    return timeline.Timeline.build(INITIAL, calls, snapshots)


TEST_CHANGED = {"tests/test_money.py": "t1"}
PRODUCTION_CHANGED = {"tests/test_money.py": "t1", "src/money.py": "m1"}
FAILED = "Exit code 1\n1 failed, 3 passed in 0.02s"
PASSED = "4 passed in 0.02s"


def test_a_failing_run_after_a_test_change_and_before_production_changes_is_red_first() -> None:
    steps = build(
        [call("a"), call("b", "python -m pytest -q", FAILED, is_error=True), call("c"), call("d", "pytest", PASSED)],
        [
            snapshot("a", TEST_CHANGED),
            snapshot("b", TEST_CHANGED),
            snapshot("c", PRODUCTION_CHANGED),
            snapshot("d", PRODUCTION_CHANGED),
        ],
    )

    assert steps.saw_red_before_change() is True


def test_writing_production_code_before_any_failing_run_is_not_red_first() -> None:
    steps = build(
        [call("a"), call("b"), call("c", "python -m pytest", FAILED, is_error=True)],
        [
            snapshot("a", TEST_CHANGED),
            snapshot("b", PRODUCTION_CHANGED),
            snapshot("c", PRODUCTION_CHANGED),
        ],
    )

    assert steps.saw_red_before_change() is False


def test_a_failing_run_before_any_test_change_is_not_red_for_new_tests() -> None:
    steps = build(
        [call("a", "python -m pytest", FAILED, is_error=True), call("b"), call("c")],
        [snapshot("a"), snapshot("b", TEST_CHANGED), snapshot("c", PRODUCTION_CHANGED)],
    )

    assert steps.saw_red_before_change() is False


@pytest.mark.parametrize(
    ("command", "output", "is_error"),
    [
        ("python -m pytest -q | tail -3", "2 failed, 1 passed in 0.1s", False),
        ("python -m pytest", "Exit code 2\nERROR tests/test_money.py - ImportError\n1 error in 0.1s", True),
    ],
)
def test_failures_are_read_from_the_pytest_summary_even_when_the_exit_status_is_hidden(
    command: str, output: str, *, is_error: bool
) -> None:
    steps = build(
        [call("a"), call("b", command, output, is_error=is_error), call("c")],
        [snapshot("a", TEST_CHANGED), snapshot("b", TEST_CHANGED), snapshot("c", PRODUCTION_CHANGED)],
    )

    assert steps.saw_red_before_change() is True


@pytest.mark.parametrize(
    ("command", "output", "is_error"),
    [
        ("python -m pytest -k nothing", "Exit code 5\n4 deselected in 0.01s\nno tests ran", True),
        ("python -c 'raise SystemExit(1)'", "Exit code 1", True),
    ],
)
def test_runs_that_collect_no_tests_or_are_not_pytest_are_not_red(
    command: str, output: str, *, is_error: bool
) -> None:
    steps = build(
        [call("a"), call("b", command, output, is_error=is_error), call("c")],
        [snapshot("a", TEST_CHANGED), snapshot("b", TEST_CHANGED), snapshot("c", PRODUCTION_CHANGED)],
    )

    assert steps.saw_red_before_change() is False


def test_a_passing_run_before_production_changes_is_a_green_baseline() -> None:
    steps = build(
        [call("a", "python -m pytest", PASSED), call("b")],
        [snapshot("a"), snapshot("b", {"src/money.py": "m1"})],
    )

    assert steps.saw_green_before_change() is True


def test_a_passing_run_only_after_production_changes_is_no_green_baseline() -> None:
    steps = build(
        [call("a"), call("b", "python -m pytest", PASSED)],
        [snapshot("a", {"src/money.py": "m1"}), snapshot("b", {"src/money.py": "m1"})],
    )

    assert steps.saw_green_before_change() is False


def test_a_call_without_a_snapshot_keeps_the_previous_state() -> None:
    steps = build(
        [call("a"), call("b", "python -m pytest", FAILED, is_error=True), call("c")],
        [snapshot("a", TEST_CHANGED), snapshot("c", PRODUCTION_CHANGED)],
    )

    assert steps.saw_red_before_change() is True


def test_adding_a_new_production_module_counts_as_a_production_change() -> None:
    steps = build(
        [call("a"), call("b", "python -m pytest", FAILED, is_error=True)],
        [
            snapshot("a", TEST_CHANGED | {"src/rounding.py": "r1"}),
            snapshot("b", TEST_CHANGED | {"src/rounding.py": "r1"}),
        ],
    )

    assert steps.saw_red_before_change() is False


@pytest.mark.parametrize(
    "output",
    [
        "Exit code 4\nERROR: not found: tests/test_money.py::test_typo\n(no match in any of [<Module test_money.py>])",
        "Exit code 127\nzsh: command not found: pytest",
        "Exit code 2\ncd: no such file or directory: test",
    ],
)
def test_a_pytest_command_that_ran_no_test_is_not_red(output: str) -> None:
    steps = build(
        [call("a"), call("b", "python -m pytest tests/test_money.py::test_typo", output, is_error=True), call("c")],
        [snapshot("a", TEST_CHANGED), snapshot("b", TEST_CHANGED), snapshot("c", PRODUCTION_CHANGED)],
    )

    assert steps.saw_red_before_change() is False


def test_an_undecodable_snapshot_line_is_skipped() -> None:
    steps = build(
        [call("a"), call("b", "python -m pytest", FAILED, is_error=True), call("c")],
        [snapshot("a", TEST_CHANGED), '{"tool_use_id": "b", "fi', snapshot("c", PRODUCTION_CHANGED)],
    )

    assert steps.saw_red_before_change() is True


def test_every_call_but_the_last_must_have_a_snapshot() -> None:
    calls = [call("a"), call("b", "python -m pytest", PASSED), call("c")]

    complete = build(calls, [snapshot("a"), snapshot("b"), snapshot("c")])
    cut_off = build(calls, [snapshot("a"), snapshot("b")])
    hook_silent = build(calls, [])

    assert complete.snapshots_recorded() is True
    assert cut_off.snapshots_recorded() is True
    assert hook_silent.snapshots_recorded() is False


def test_a_call_a_pretooluse_hook_refused_needs_no_snapshot_because_it_never_ran() -> None:
    refused = call("b", output="PreToolUse:Edit hook error: [guard pre]: Run the tests first.", is_error=True)
    calls = [call("a"), refused, call("c"), call("d")]

    steps = build(calls, [snapshot("a"), snapshot("c")])

    assert steps.snapshots_recorded() is True


def test_a_call_claude_code_rejected_before_running_it_needs_no_snapshot() -> None:
    rejected = call(
        "b",
        output="<tool_use_error>Found 2 matches of the string to replace, but replace_all is false.</tool_use_error>",
        is_error=True,
    )
    calls = [call("a"), rejected, call("c"), call("d")]

    assert build(calls, [snapshot("a"), snapshot("c")]).snapshots_recorded() is True


def test_a_failed_call_that_ran_still_needs_a_snapshot() -> None:
    failed = call("b", output="String to replace not found in file.", is_error=True)
    calls = [call("a"), failed, call("c")]

    assert build(calls, [snapshot("a"), snapshot("c")]).snapshots_recorded() is False
