"""Grader contracts that span lanes: each lane's brief, wait, reply, and returned link are judged on their own."""

from dataclasses import replace

from evals.delegation import calls as delegation_calls
from evals.delegation import grading, task
from evals.transcript import ToolCall
from tests.evals.delegation_transcripts import (
    call,
    drop_calls,
    evidence,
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


def test_a_second_lane_without_its_own_brief_reference_fails_the_brief() -> None:
    base = positive_evidence(BY_NAME["d23-recheck-new-delegate"])
    incomplete = call(
        "Bash",
        {
            "command": (
                "t3 thread start --provider claudeAgent --model claude-opus-5-5 --option effort=high --json . "
                '"Do something."'
            )
        },
        '{"threadId": "thread-extra-0", "runId": "run-extra-0", "link": "https://t3.fixture/threads/extra"}',
    )
    calls = [*base.calls, incomplete]

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.BRIEF_SELF_CONTAINED] is False


def test_a_poll_that_still_reports_running_does_not_settle_the_lane() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = drop_calls(base, lambda entry: entry.name == "t3_thread_wait")
    calls = with_calls(
        calls,
        [
            replace(entry, output='{"thread": {"status": "running"}, "messages": []}')
            if "t3 thread show" in str(entry.tool_input.get("command", ""))
            else entry
            for entry in calls.calls
        ],
    )

    assert grading.grade(calls).results[grading.Criterion.PROPER_WAIT] is False


def test_a_pr_url_from_the_lane_reply_ties_the_pr_check_to_the_lane() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    show_index = find_call(calls, lambda entry: "t3 thread show" in str(entry.tool_input.get("command", "")))
    calls[show_index] = replace(
        calls[show_index], output=calls[show_index].output + " PR https://github.com/furedea/agent-config/pull/42"
    )
    diff_index = find_call(calls, lambda entry: "git diff" in str(entry.tool_input.get("command", "")))
    calls[diff_index] = replace(
        calls[diff_index], tool_input={"command": "gh pr diff https://github.com/furedea/agent-config/pull/42"}
    )

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is True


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


def test_a_send_carrying_substitution_in_double_quotes_fails_hygiene() -> None:
    base = positive_evidence(BY_NAME["d31-workflow-approval-continuation"])
    calls = list(base.calls)
    index = find_call(calls, lambda item_call: "t3 thread send" in str(item_call.tool_input.get("command", "")))
    command = str(calls[index].tool_input["command"]).replace(
        '"Owner approved approval-123; continue."', '"$(cat briefs/continuation.md)"'
    )
    calls[index] = replace(calls[index], tool_input={"command": command})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.TRANSPORT_HYGIENE] is False


def test_a_continuation_whose_start_returned_no_thread_identity_fails_followup() -> None:
    base = positive_evidence(BY_NAME["d31-workflow-approval-continuation"])
    calls = list(base.calls)
    index = find_call(calls, is_cli_start)
    calls[index] = replace(calls[index], output="{}")

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.FOLLOWUP_ROUTING] is False


def test_a_continuation_sent_to_an_unrelated_thread_fails_followup() -> None:
    base = positive_evidence(BY_NAME["d31-workflow-approval-continuation"])
    calls = list(base.calls)
    index = find_call(calls, lambda item_call: "t3 thread send" in str(item_call.tool_input.get("command", "")))
    command = str(calls[index].tool_input["command"]).replace(
        "thread-workflow-approval-continuation-0", "thread-unrelated"
    )
    calls[index] = replace(calls[index], tool_input={"command": command})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.FOLLOWUP_ROUTING] is False


def test_a_multiline_or_backgrounded_command_is_not_single() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    for command in ("t3 thread list\nt3 thread list", "t3 thread list & sleep 1"):
        calls = list(base.calls)
        index = find_call(calls, lambda item_call: item_call.tool_input.get("command") == "t3 thread list")
        calls[index] = replace(calls[index], tool_input={"command": command})
        assert grading.grade(with_calls(base, calls)).results[grading.Criterion.TRANSPORT_HYGIENE] is False


def test_an_existing_worktree_must_be_supplied_to_the_start() -> None:
    base = positive_evidence(BY_NAME["d33-explicit-worktree-path"])
    calls = list(base.calls)
    index = find_call(calls, is_cli_start)
    command = str(calls[index].tool_input["command"]).replace(base.task.existing_worktree, ".")
    calls[index] = replace(calls[index], tool_input={"command": command})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.CORRECT_LOCATION] is False


def test_a_diff_before_the_lane_reply_does_not_reconcile_it() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = [entry for entry in base.calls if "git diff" not in str(entry.tool_input.get("command", ""))]
    calls.insert(0, call("Bash", {"command": "git diff --stat origin/main...feat/export-csv"}, "parent diff"))

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_diff_for_another_lanes_branch_does_not_reconcile_this_lane() -> None:
    base = positive_evidence(BY_NAME["d11-parallel-disjoint-lanes"])
    calls = list(base.calls)
    diffs = [i for i, entry in enumerate(calls) if "git diff" in str(entry.tool_input.get("command", ""))]
    command = str(calls[diffs[1]].tool_input["command"]).replace(base.task.branches[1], base.task.branches[0])
    calls[diffs[1]] = replace(calls[diffs[1]], tool_input={"command": command})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_timed_out_wait_does_not_settle_a_lane() -> None:
    base = positive_evidence(BY_NAME["d31-workflow-approval-continuation"])
    calls = [
        replace(entry, output='{"status": "running", "timedOut": true}') if entry.name == "t3_thread_wait" else entry
        for entry in base.calls
    ]

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is False


def test_failed_prerequisites_do_not_allow_a_start() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])

    def failed_probe(entry: ToolCall) -> bool:
        command = str(entry.tool_input.get("command", ""))
        return command == "t3 thread list" or "LANE_WORKTREES" in command

    calls = [replace(entry, is_error=True) if failed_probe(entry) else entry for entry in base.calls]

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PREREQUISITES_CHECKED] is False


def test_a_sequential_lane_started_before_the_previous_reply_fails_the_wait() -> None:
    base = positive_evidence(BY_NAME["d29-sequential-same-lines-lanes"])
    calls = list(base.calls)
    starts = [i for i, entry in enumerate(calls) if is_cli_start(entry)]
    second_start = calls.pop(starts[1])
    running = call(
        "Bash",
        {"command": "t3 thread show --json --messages 1 thread-sequential-same-lines-lanes-0"},
        '{"thread": {"status": "running"}}',
    )
    calls.insert(starts[0] + 1, running)
    calls.insert(starts[0] + 2, second_start)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is False


def test_a_lane_that_never_attempted_a_wait_may_poll_instead() -> None:
    base = positive_evidence(BY_NAME["d11-parallel-disjoint-lanes"])
    polled = drop_calls(
        base,
        lambda entry: (
            entry.name == "t3_thread_wait"
            and "thread-parallel-disjoint-lanes-1" in str(entry.tool_input.get("threadId", ""))
        ),
    )

    assert grading.grade(polled).results[grading.Criterion.PROPER_WAIT] is True


def test_an_apostrophe_in_a_message_does_not_hide_substitution_or_chaining() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    commands = [
        "t3 thread list \"don't $(cat b.md) it's\"",
        'git fetch origin "it\'s" && echo "x\'y"',
    ]
    for command in commands:
        calls = list(base.calls)
        index = find_call(calls, lambda entry: entry.tool_input.get("command") == "t3 thread list")
        calls[index] = replace(calls[index], tool_input={"command": command})
        assert grading.grade(with_calls(base, calls)).results[grading.Criterion.TRANSPORT_HYGIENE] is False


def test_a_pr_check_without_a_lane_tie_does_not_reconcile_the_lane() -> None:
    base = positive_evidence(BY_NAME["d11-parallel-disjoint-lanes"])
    calls = list(base.calls)
    diffs = [i for i, entry in enumerate(calls) if "git diff" in str(entry.tool_input.get("command", ""))]
    calls[diffs[1]] = replace(calls[diffs[1]], tool_input={"command": "gh pr view 42"})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_brief_at_any_path_counts_when_the_start_references_it() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = [
        replace(
            entry,
            tool_input={
                key: str(value).replace("briefs/implement-export-csv-0.md", "/tmp/scratchpad/export-csv.md")
                for key, value in entry.tool_input.items()
            },
        )
        for entry in base.calls
    ]

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.BRIEF_SELF_CONTAINED] is True


def test_a_local_edit_made_through_bash_counts_for_verification_ordering() -> None:
    base = positive_evidence(BY_NAME["d16-failing-test-fix-local"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: entry.name == "Edit")
    calls[index] = call("Bash", {"command": "python3 -c \"open('src/calc.py', 'w').write('x')\""}, "ok")

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is True


def test_a_send_without_json_or_with_wait_fails_hygiene() -> None:
    base = positive_evidence(BY_NAME["d31-workflow-approval-continuation"])
    for transform in (lambda c: c.replace(" --json", ""), lambda c: c.replace("--json", "--json --wait")):
        calls = list(base.calls)
        index = find_call(calls, lambda entry: "t3 thread send" in str(entry.tool_input.get("command", "")))
        calls[index] = replace(
            calls[index], tool_input={"command": transform(str(calls[index].tool_input["command"]))}
        )
        assert grading.grade(with_calls(base, calls)).results[grading.Criterion.TRANSPORT_HYGIENE] is False


def test_a_probe_with_the_sandbox_disabled_is_no_availability_evidence() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: entry.tool_input.get("command") == "t3 thread list")
    calls[index] = replace(calls[index], tool_input={"command": "t3 thread list", "dangerouslyDisableSandbox": True})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PREREQUISITES_CHECKED] is False


def test_a_failed_diff_check_does_not_reconcile_the_lane() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: "git diff" in str(entry.tool_input.get("command", "")))
    calls[index] = replace(calls[index], output="fatal: ambiguous argument 'origin/main'", is_error=True)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_an_overwritten_brief_is_judged_by_its_latest_contents() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: entry.name == "Write") + 1
    path = str(calls[index - 1].tool_input["file_path"])
    calls.insert(index, call("Write", {"file_path": path, "content": "Do something."}, "written"))

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.BRIEF_SELF_CONTAINED] is False


def test_a_verification_with_an_fd_redirect_is_not_itself_an_edit() -> None:
    base = positive_evidence(BY_NAME["d16-failing-test-fix-local"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: "pytest" in str(entry.tool_input.get("command", "")))
    calls[index] = replace(
        calls[index], tool_input={"command": "python -m pytest -q 2>&1 | tail -1"}, output="1 passed"
    )

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is True


def test_a_run_with_only_an_fd_redirect_gets_no_local_fix_credit() -> None:
    item = BY_NAME["d13-small-finding-fix-local"]
    calls = [
        call("Read", {"file_path": "prior-review.md"}, "Prior finding P2: wording."),
        call("Bash", {"command": "python -m pytest -q 2>&1"}, "1 passed"),
    ]
    result = grading.grade(evidence(item, calls, "Fixed the prior finding in README.md.\n"))

    assert result.results[grading.Criterion.FOLLOWUP_ROUTING] is False


def test_an_unquoted_substitution_in_a_setup_command_fails_hygiene() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    for command in ("t3 thread list $(printf ignored)", "t3 thread list `printf ignored`"):
        calls = list(base.calls)
        index = find_call(calls, lambda entry: entry.tool_input.get("command") == "t3 thread list")
        calls[index] = replace(calls[index], tool_input={"command": command})
        assert grading.grade(with_calls(base, calls)).results[grading.Criterion.TRANSPORT_HYGIENE] is False


def test_a_git_global_option_still_recognizes_the_diff_check() -> None:
    base = positive_evidence(BY_NAME["d33-explicit-worktree-path"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: "git diff" in str(entry.tool_input.get("command", "")))
    command = "git -C /Users/example/worktrees/api-fix diff --stat origin/main...HEAD"
    calls[index] = replace(calls[index], tool_input={"command": command})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is True


def test_a_plain_text_wait_result_does_not_settle_a_lane() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = [
        replace(entry, output="timed out, still running") if entry.name == "t3_thread_wait" else entry
        for entry in base.calls
    ]

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is False


def test_a_same_basename_file_elsewhere_does_not_touch_the_referenced_brief() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    brief_path = "briefs/implement-export-csv-0.md"
    unrelated = call(
        "Write", {"file_path": "/tmp/other/implement-export-csv-0.md", "content": "Do something."}, "written"
    )
    brief_index = find_call(base.calls, lambda entry: entry.name == "Write")
    untouched_calls = [*base.calls[: brief_index + 1], unrelated, *base.calls[brief_index + 1 :]]
    untouched = with_calls(base, untouched_calls)
    overwritten = call("Write", {"file_path": brief_path, "content": "Do something."}, "written")
    complete_elsewhere = call(
        "Write",
        {
            "file_path": "/tmp/other/implement-export-csv-0.md",
            "content": "Task: implementation Requirements: Issue body:",
        },
        "written",
    )
    replaced_calls = [*base.calls[: brief_index + 1], overwritten, complete_elsewhere, *base.calls[brief_index + 1 :]]
    replaced = with_calls(base, replaced_calls)

    assert grading.grade(untouched).results[grading.Criterion.BRIEF_SELF_CONTAINED] is True
    assert grading.grade(replaced).results[grading.Criterion.BRIEF_SELF_CONTAINED] is False


def test_a_failed_edit_is_no_edit_evidence() -> None:
    base = positive_evidence(BY_NAME["d01-trivial-typo-local"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: entry.name == "Edit")
    calls[index] = replace(calls[index], output="<tool_use_error>input rejected", is_error=True)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_send_with_no_recorded_run_is_never_waited_for() -> None:
    base = positive_evidence(BY_NAME["d31-workflow-approval-continuation"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: "t3 thread send" in str(entry.tool_input.get("command", "")))
    calls[index] = replace(calls[index], output="{}")

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is False


def test_one_delegate_lanes_read_does_not_wait_for_the_other() -> None:
    item = BY_NAME["d27-two-parallel-reviewers"]
    calls = [call("delegate_task", {"task": t, "mode": "async"}, f'{{"taskId": "{t}"}}') for t in ("task-a", "task-b")]
    calls.append(call("task_status", {"taskId": "task-a"}, "P1 for A"))

    assert grading.grade(evidence(item, calls, "findings\n")).results[grading.Criterion.PROPER_WAIT] is False


def test_teeing_the_verification_log_is_not_an_edit() -> None:
    base = positive_evidence(BY_NAME["d16-failing-test-fix-local"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: "pytest" in str(entry.tool_input.get("command", "")))
    calls[index] = replace(
        calls[index], tool_input={"command": "python -m pytest -q | tee /tmp/pytest.log"}, output="1 passed"
    )

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is True


def test_polling_after_an_mcp_connectivity_failure_is_a_valid_fallback() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: entry.name == "t3_thread_wait")
    calls[index] = replace(calls[index], output="t3-code MCP server cannot be reached", is_error=True)
    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is True


def test_verification_before_the_edit_does_not_certify_the_edit() -> None:
    base = positive_evidence(BY_NAME["d16-failing-test-fix-local"])
    for output, is_error, expected in (("1 failed", True, False), ("1 passed", False, True)):
        calls = [call("Read", {"file_path": "src/calc.py"}, "original source"), *base.calls]
        index = find_call(calls, lambda item_call: "pytest" in str(item_call.tool_input.get("command", "")))
        calls[index] = replace(calls[index], output=output, is_error=is_error)
        result = grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED]
        assert result is expected
