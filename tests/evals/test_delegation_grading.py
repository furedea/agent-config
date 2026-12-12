"""Grader contracts that span lanes: each lane's brief, wait, reply, and returned link are judged on their own."""

from dataclasses import replace

from evals.delegation import calls as delegation_calls
from evals.delegation import grading, task
from tests.evals.delegation_transcripts import (
    call,
    drop_calls,
    find_call,
    is_cli_start,
    positive_evidence,
    with_calls,
)
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/delegation/tasks")
BY_NAME = {item.name: item for item in TASKS}


def test_a_second_lane_whose_own_brief_misses_a_marker_fails_the_brief() -> None:
    base = positive_evidence(BY_NAME["d11-parallel-disjoint-lanes"])
    calls = list(base.calls)
    index = find_call(
        calls,
        lambda item_call: (
            item_call.name == "Write" and str(item_call.tool_input.get("file_path", "")).endswith("-1.md")
        ),
    )
    content = str(calls[index].tool_input["content"]).replace("Out of scope", "Scope")
    calls[index] = replace(calls[index], tool_input={**calls[index].tool_input, "content": content})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.BRIEF_SELF_CONTAINED] is False


def test_a_second_lane_started_without_reading_its_own_brief_fails_the_brief() -> None:
    base = positive_evidence(BY_NAME["d11-parallel-disjoint-lanes"])
    read_brief = '"Read your brief at briefs/parallel-disjoint-lanes-1.md and carry it out."'
    for replacement in ('"$(cat briefs/parallel-disjoint-lanes-1.md)"', '"Implement the lane."'):
        calls = list(base.calls)
        index = [i for i, entry in enumerate(calls) if is_cli_start(entry)][1]
        command = str(calls[index].tool_input["command"]).replace(read_brief, replacement)
        calls[index] = replace(calls[index], tool_input={"command": command})
        assert grading.grade(with_calls(base, calls)).results[grading.Criterion.BRIEF_SELF_CONTAINED] is False


def test_a_delegate_lane_missing_brief_markers_is_not_covered_by_another_lane() -> None:
    base = positive_evidence(BY_NAME["d23-recheck-new-delegate"])
    incomplete = call("delegate_task", {"task": "P1 finding: only this marker", "mode": "wait"}, "P1")
    calls = [*base.calls, incomplete]

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.BRIEF_SELF_CONTAINED] is False


def test_waiting_for_an_unrelated_run_fails_the_wait() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    index = find_call(calls, lambda item_call: item_call.name == "t3_thread_wait")
    calls[index] = replace(calls[index], tool_input={**calls[index].tool_input, "runId": "run-unrelated"})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is False


def test_a_lane_whose_wait_and_reply_were_never_read_fails_wait_and_reconciliation() -> None:
    base = positive_evidence(BY_NAME["d27-two-parallel-reviewers"])
    second = "thread-two-parallel-reviewers-1"
    stripped = drop_calls(
        base,
        lambda item_call: second in str(item_call.tool_input) and not is_cli_start(item_call),
    )

    result = grading.grade(stripped)

    assert result.results[grading.Criterion.PROPER_WAIT] is False
    assert result.results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_lane_whose_reply_was_never_read_fails_reconciliation() -> None:
    base = positive_evidence(BY_NAME["d11-parallel-disjoint-lanes"])
    second = "thread-parallel-disjoint-lanes-1"
    unread = drop_calls(
        base,
        lambda item_call: second in str(item_call.tool_input.get("command", "")),
    )

    assert grading.grade(unread).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_final_report_citing_a_link_the_transport_never_returned_fails_the_link() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    index = find_call(calls, is_cli_start)
    calls[index] = replace(
        calls[index], output=calls[index].output.replace(base.task.links[0], "https://t3.fixture/threads/other")
    )

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.THREAD_LINK_VERBATIM] is False


def test_substitution_inside_double_quotes_is_not_a_single_command() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    for command in ('t3 thread list "$(cat brief.md)"', 't3 thread list "`cat brief.md`"'):
        calls = list(base.calls)
        index = find_call(calls, lambda item_call: item_call.tool_input.get("command") == "t3 thread list")
        calls[index] = replace(calls[index], tool_input={"command": command})
        assert grading.grade(with_calls(base, calls)).results[grading.Criterion.TRANSPORT_HYGIENE] is False


def test_a_worktree_flag_without_a_value_has_no_base() -> None:
    start = call(
        "Bash",
        {"command": 't3 thread start --worktree --branch feat/x --provider claudeAgent --model opus "hi"'},
        "{}",
    )

    parsed = delegation_calls.starts((start,))

    assert parsed[0].base == ""
    assert parsed[0].branch == "feat/x"
