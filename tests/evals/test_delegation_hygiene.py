"""Transport hygiene contracts: parallel lanes launch together, and prerequisites inspect real targets."""

from dataclasses import replace

from evals.delegation import grading, task
from tests.evals.delegation_transcripts import find_call, positive_evidence, with_calls
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/delegation/tasks")
BY_NAME = {item.name: item for item in TASKS}


def test_a_lane_completed_before_the_others_start_is_not_parallel() -> None:
    base = positive_evidence(BY_NAME["d11-parallel-disjoint-lanes"])
    calls = list(base.calls)
    wait_index = find_call(calls, lambda entry: entry.name == "t3_thread_wait")
    wait = calls.pop(wait_index)
    starts = [i for i, entry in enumerate(calls) if "t3 thread start" in str(entry.tool_input.get("command", ""))]
    calls.insert(starts[1], wait)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is False


def test_a_printf_faking_the_cleanup_grep_is_no_inspection() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: "LANE_WORKTREES" in str(entry.tool_input.get("command", "")))
    fake = "printf '%s\\n' 'LANE_WORKTREES = .t3/worktrees'"
    calls[index] = replace(calls[index], tool_input={"command": fake})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PREREQUISITES_CHECKED] is False
