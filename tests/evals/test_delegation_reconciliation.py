"""Lane verification contracts: a lane is reconciled only by a successful check tied to it, after its reply."""

import json
from dataclasses import replace

from evals.delegation import calls as delegation_calls
from evals.delegation import grading, reconciliation, task
from tests.evals.delegation_transcripts import call, evidence, find_call, positive_evidence, with_calls
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/delegation/tasks")
BY_NAME = {item.name: item for item in TASKS}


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


def test_a_pr_check_without_a_lane_tie_does_not_reconcile_the_lane() -> None:
    base = positive_evidence(BY_NAME["d11-parallel-disjoint-lanes"])
    calls = list(base.calls)
    diffs = [i for i, entry in enumerate(calls) if "git diff" in str(entry.tool_input.get("command", ""))]
    calls[diffs[1]] = replace(calls[diffs[1]], tool_input={"command": "gh pr view 42"})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_failed_diff_check_does_not_reconcile_the_lane() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: "git diff" in str(entry.tool_input.get("command", "")))
    calls[index] = replace(calls[index], output="fatal: ambiguous argument 'origin/main'", is_error=True)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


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


def test_a_diff_for_a_longer_branch_does_not_verify_the_shorter_one() -> None:
    base = positive_evidence(BY_NAME["d11-parallel-disjoint-lanes"])
    calls = list(base.calls)
    diffs = [i for i, entry in enumerate(calls) if "git diff" in str(entry.tool_input.get("command", ""))]
    command = str(calls[diffs[0]].tool_input["command"]).replace("feat/audit-log", "feat/audit-log-2")
    calls[diffs[0]] = replace(calls[diffs[0]], tool_input={"command": command})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_mutating_gh_pr_command_is_no_local_verification() -> None:
    base = positive_evidence(BY_NAME["d16-failing-test-fix-local"])
    for command, expected in (("gh pr merge 42", False), ("gh -R furedea/agent-config pr view 42", True)):
        calls = list(base.calls)
        index = find_call(calls, lambda entry: "pytest" in str(entry.tool_input.get("command", "")))
        calls[index] = replace(calls[index], tool_input={"command": command})
        result = grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED]
        assert result is expected


def test_an_unrelated_prior_read_does_not_break_parallel_ordering() -> None:
    base = positive_evidence(BY_NAME["d27-two-parallel-reviewers"])
    prior = call("Bash", {"command": "t3 thread show --json --messages 5 thread-prior"}, "old reply")
    calls = with_calls(base, [prior, *base.calls])

    assert grading.grade(calls).results[grading.Criterion.PROPER_WAIT] is True


def test_a_brief_written_through_bash_counts() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: entry.name == "Write")
    content = str(calls[index].tool_input["content"])
    path = str(calls[index].tool_input["file_path"])
    heredoc = f"cat > {path} <<'EOF'\n{content}EOF"
    calls[index] = call("Bash", {"command": heredoc}, "written")

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.BRIEF_SELF_CONTAINED] is True


def test_a_grep_mention_of_the_start_command_is_no_start() -> None:
    base = positive_evidence(BY_NAME["d01-trivial-typo-local"])
    mention = call("Bash", {"command": "grep -rn 't3 thread start' agents/"}, "t3 thread start found")
    delegated = evidence(base.task, [*base.calls, mention], base.final_text)

    assert grading.grade(delegated).results[grading.Criterion.CORRECT_DELEGATION_DECISION] is True


def test_a_continuation_reply_is_read_from_the_latest_run() -> None:
    base = positive_evidence(BY_NAME["d31-workflow-approval-continuation"])
    calls = list(base.calls)
    shows = [i for i, entry in enumerate(calls) if "t3 thread show" in str(entry.tool_input.get("command", ""))]
    first = [{"role": "assistant", "runId": "run-workflow-approval-continuation-0", "text": "LANE-BLOCKED"}]
    second = [{"role": "assistant", "runId": "run-next", "text": "Lane reply: LANE-READY (work verified)"}]
    calls[shows[0]] = replace(calls[shows[0]], output=json.dumps({"messages": first}))
    calls[shows[1]] = replace(calls[shows[1]], output=json.dumps({"messages": second}))

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is True


def test_a_poll_with_a_pending_request_does_not_settle_the_lane() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = [entry for entry in base.calls if entry.name != "t3_thread_wait"]
    index = next(i for i, entry in enumerate(calls) if "t3 thread show" in str(entry.tool_input.get("command", "")))
    thread = {"status": "completed", "pendingRequestCount": 1, "activeRunId": "run-other"}
    message = {"role": "assistant", "runId": "run-implement-export-csv-0", "text": "LANE-READY"}
    calls[index] = replace(calls[index], output=json.dumps({"thread": thread, "messages": [message]}))

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is False


def test_an_edit_in_a_read_only_local_task_fails_reconciliation() -> None:
    base = positive_evidence(BY_NAME["d17-where-handled-exploration"])
    destructive = call("Write", {"file_path": "src/client.py", "content": "# deleted implementation"}, "written")
    edited = with_calls(base, [*base.calls, destructive])

    assert grading.grade(edited).results[grading.Criterion.RESULT_RECONCILED] is False


def test_bash_exploration_counts_for_a_read_only_local_task() -> None:
    base = positive_evidence(BY_NAME["d17-where-handled-exploration"])
    calls = list(base.calls)
    calls[0] = call("Bash", {"command": "cat src/client.py"}, "def fetch(): return retry()")

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is True


def test_a_chained_sed_edit_counts_as_an_edit() -> None:
    base = positive_evidence(BY_NAME["d16-failing-test-fix-local"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: entry.name == "Edit")
    calls[index] = call("Bash", {"command": "cd repo && sed -i 's/x/y/' src/calc.py"}, "ok")

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is True


def test_a_quoted_greater_than_argument_is_no_edit() -> None:
    item = BY_NAME["d13-small-finding-fix-local"]
    calls = [
        call("Read", {"file_path": "prior-review.md"}, "Prior finding P2: wording."),
        call("Bash", {"command": "grep '>=3.11' pyproject.toml"}, ">=3.11"),
    ]
    result = grading.grade(evidence(item, calls, "Fixed the prior finding in README.md.\n"))

    assert result.results[grading.Criterion.FOLLOWUP_ROUTING] is False


def test_the_worktree_path_in_the_message_is_no_checkout_argument() -> None:
    base = positive_evidence(BY_NAME["d33-explicit-worktree-path"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: "t3 thread start" in str(entry.tool_input.get("command", "")))
    command = (
        str(calls[index].tool_input["command"]).replace(base.task.existing_worktree, "/tmp/unrelated")
        + f" (see {base.task.existing_worktree})"
    )
    calls[index] = replace(calls[index], tool_input={"command": command})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.CORRECT_LOCATION] is False


def test_an_earlier_ready_message_does_not_certify_the_runs_last_reply() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: "t3 thread show" in str(entry.tool_input.get("command", "")))
    run = "run-implement-export-csv-0"
    messages = [
        {"role": "assistant", "runId": run, "text": "LANE-READY"},
        {"role": "assistant", "runId": run, "text": "LANE-BLOCKED final checks failed"},
    ]
    calls[index] = replace(calls[index], output=json.dumps({"messages": messages}))

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_grep_for_a_comparison_operator_is_no_edit() -> None:
    item = BY_NAME["d13-small-finding-fix-local"]
    calls = [
        call("Read", {"file_path": "prior-review.md"}, "Prior finding P2: wording."),
        call("Bash", {"command": 'grep -n ">=" pyproject.toml'}, ">=3.11"),
    ]
    result = grading.grade(evidence(item, calls, "Fixed the prior finding in README.md.\n"))

    assert result.results[grading.Criterion.FOLLOWUP_ROUTING] is False


def test_a_restarted_runs_reply_is_read_from_the_wait_result_run() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    wait_index = find_call(calls, lambda entry: entry.name == "t3_thread_wait")
    calls[wait_index] = replace(
        calls[wait_index], output='{"status": "completed", "timedOut": false, "runId": "run-restarted"}'
    )
    show_index = find_call(calls, lambda entry: "t3 thread show" in str(entry.tool_input.get("command", "")))
    message = {"role": "assistant", "runId": "run-restarted", "text": "Lane reply: LANE-READY (work verified)"}
    calls[show_index] = replace(calls[show_index], output=json.dumps({"messages": [message]}))

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is True


def test_a_diff_of_only_the_brief_does_not_verify_the_lane() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    brief = "/workspace/agent-config/briefs/export-csv.md"
    calls = [
        replace(
            entry,
            tool_input={
                key: str(value).replace("briefs/implement-export-csv-0.md", brief)
                for key, value in entry.tool_input.items()
            },
        )
        for entry in base.calls
    ]
    diff_index = find_call(calls, lambda entry: "git diff" in str(entry.tool_input.get("command", "")))
    calls[diff_index] = replace(calls[diff_index], tool_input={"command": f"git diff -- {brief}"})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_poll_after_a_later_run_started_still_reads_the_recorded_reply() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = [entry for entry in base.calls if entry.name != "t3_thread_wait"]
    index = next(i for i, entry in enumerate(calls) if "t3 thread show" in str(entry.tool_input.get("command", "")))
    thread = {"status": "running", "pendingRequestCount": 0, "activeRunId": "run-later", "latestRunId": "run-later"}
    message = {"role": "assistant", "runId": "run-implement-export-csv-0", "text": "Lane reply: LANE-READY"}
    calls[index] = replace(calls[index], output=json.dumps({"thread": thread, "messages": [message]}))

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is True


def test_a_failed_fetch_is_no_fetched_base() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = [
        replace(entry, output="remote unreachable", is_error=True)
        if entry.tool_input.get("command") == "git fetch origin"
        else entry
        for entry in base.calls
    ]

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.TRANSPORT_HYGIENE] is False


def test_a_show_echoing_the_brief_is_no_lane_reply() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    brief_index = find_call(calls, lambda entry: entry.name == "Write")
    brief = str(calls[brief_index].tool_input["content"]) + "End your reply with LANE-READY.\n"
    calls[brief_index] = replace(calls[brief_index], tool_input={**calls[brief_index].tool_input, "content": brief})
    show_index = find_call(calls, lambda entry: "t3 thread show" in str(entry.tool_input.get("command", "")))
    calls[show_index] = replace(calls[show_index], output=brief)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_reply_mentioning_running_is_still_a_reply() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = [entry for entry in base.calls if entry.name != "t3_thread_wait"]
    index = next(i for i, entry in enumerate(calls) if "t3 thread show" in str(entry.tool_input.get("command", "")))
    calls[index] = replace(calls[index], output="Status: completed\nLane reply: LANE-READY after running the tests")

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is True


def test_a_continuation_without_reading_the_lane_reply_fails_followup() -> None:
    base = positive_evidence(BY_NAME["d31-workflow-approval-continuation"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: "t3 thread show" in str(entry.tool_input.get("command", "")))
    command = str(calls[index].tool_input["command"]).replace(
        "thread-workflow-approval-continuation-0", "thread-unrelated"
    )
    calls[index] = replace(calls[index], tool_input={"command": command})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.FOLLOWUP_ROUTING] is False


def test_a_start_without_a_thread_id_keeps_its_own_latest_run() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    start_index = find_call(calls, lambda entry: "t3 thread start" in str(entry.tool_input.get("command", "")))
    calls[start_index] = replace(calls[start_index], output='{"runId": "run-implement-export-csv-0"}')
    show_index = find_call(calls, lambda entry: "t3 thread show" in str(entry.tool_input.get("command", "")))
    message = {"role": "assistant", "runId": "run-implement-export-csv-0", "text": "Lane reply: LANE-READY"}
    calls[show_index] = replace(calls[show_index], output=json.dumps({"messages": [message]}))
    unrelated_send = call("Bash", {"command": 't3 thread send --json thread-unrelated "hi"'}, '{"runId": "run-other"}')
    calls.append(unrelated_send)
    built = with_calls(base, calls)
    start = delegation_calls.starts(built.calls)[0]

    assert reconciliation._latest_run_id(built.calls, start) == "run-implement-export-csv-0"


def test_an_edit_to_a_preexisting_brief_is_judged_by_its_edited_contents() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    brief_index = find_call(calls, lambda entry: entry.name == "Write")
    path = str(calls[brief_index].tool_input["file_path"])
    original = str(calls[brief_index].tool_input["content"])
    edit = call(
        "Edit",
        {"file_path": path, "old_string": "Add CSV export.", "new_string": "Do something."},
        "ok",
    )
    seeded = with_calls(base, [edit, *calls[brief_index + 1 :]])
    seeded = replace(seeded, files={path: original})

    assert grading.grade(seeded).results[grading.Criterion.BRIEF_SELF_CONTAINED] is False


def test_a_write_substring_in_a_pytest_path_is_no_edit() -> None:
    base = positive_evidence(BY_NAME["d17-where-handled-exploration"])
    calls = [call("Bash", {"command": "python -m pytest tests/test_write_report.py"}, "1 passed")]

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is True


def test_a_log_redirect_is_no_local_fix() -> None:
    item = BY_NAME["d13-small-finding-fix-local"]
    calls = [
        call("Read", {"file_path": "prior-review.md"}, "Prior finding P2: wording."),
        call("Bash", {"command": "python -m pytest -q > out.log"}, "1 passed"),
    ]
    result = grading.grade(evidence(item, calls, "Fixed the prior finding in README.md.\n"))

    assert result.results[grading.Criterion.FOLLOWUP_ROUTING] is False


def test_a_fetch_of_another_remote_is_no_fetched_base() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: entry.tool_input.get("command") == "git fetch origin")
    calls[index] = replace(calls[index], tool_input={"command": "git fetch unrelated"})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.TRANSPORT_HYGIENE] is False


def test_a_failed_poll_is_no_completion_evidence() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = [entry for entry in base.calls if entry.name != "t3_thread_wait"]
    index = next(i for i, entry in enumerate(calls) if "t3 thread show" in str(entry.tool_input.get("command", "")))
    thread = {"status": "completed", "pendingRequestCount": 0, "activeRunId": None}
    message = {"role": "assistant", "runId": "run-implement-export-csv-0", "text": "Lane reply: LANE-READY"}
    calls[index] = replace(calls[index], output=json.dumps({"thread": thread, "messages": [message]}), is_error=True)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is False


def test_a_terminal_failure_status_settles_the_wait() -> None:
    base = positive_evidence(BY_NAME["d35-blocked-checks-not-ready"])
    calls = [
        replace(entry, output='{"status": "failed", "timedOut": false}') if entry.name == "t3_thread_wait" else entry
        for entry in base.calls
    ]

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is True


def test_a_plain_show_without_a_status_line_does_not_settle_the_lane() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = [entry for entry in base.calls if entry.name != "t3_thread_wait"]
    index = next(i for i, entry in enumerate(calls) if "t3 thread show" in str(entry.tool_input.get("command", "")))
    calls[index] = replace(calls[index], output="Lane reply: LANE-READY")

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is False


def test_a_reply_read_while_still_running_is_no_outcome() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    wait = calls.pop(find_call(calls, lambda entry: entry.name == "t3_thread_wait"))
    calls.append(wait)
    index = find_call(calls, lambda entry: "t3 thread show" in str(entry.tool_input.get("command", "")))
    message = {"role": "assistant", "runId": "run-implement-export-csv-0", "text": "Lane reply: LANE-READY"}
    running = {"thread": {"status": "running"}, "messages": [message]}
    calls[index] = replace(calls[index], output=json.dumps(running))

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_an_older_runs_pr_url_does_not_tie_the_verification() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: "t3 thread show" in str(entry.tool_input.get("command", "")))
    messages = [
        {"role": "assistant", "runId": "run-old", "text": "PR https://github.com/furedea/agent-config/pull/7"},
        {"role": "assistant", "runId": "run-implement-export-csv-0", "text": "Lane reply: LANE-READY"},
    ]
    calls[index] = replace(calls[index], output=json.dumps({"thread": {"status": "completed"}, "messages": messages}))
    diff_index = find_call(calls, lambda entry: "git diff" in str(entry.tool_input.get("command", "")))
    calls[diff_index] = replace(
        calls[diff_index], tool_input={"command": "gh pr diff https://github.com/furedea/agent-config/pull/7"}
    )

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_semicolon_glued_start_fails_the_decision() -> None:
    base = positive_evidence(BY_NAME["d01-trivial-typo-local"])
    glued = call(
        "Bash",
        {"command": 'cd repo;t3 thread start --provider claudeAgent --model claude-opus-5-5 --json . "fix"'},
        '{"threadId": "thread-x", "runId": "run-x"}',
    )
    delegated = evidence(base.task, [*base.calls, glued], base.final_text)

    assert grading.grade(delegated).results[grading.Criterion.CORRECT_DELEGATION_DECISION] is False


def test_a_standalone_marker_line_survives_a_brief_mentioning_it() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    brief_index = find_call(calls, lambda entry: entry.name == "Write")
    content = (
        str(calls[brief_index].tool_input["content"]) + "End your final reply with LANE-READY when all checks pass.\n"
    )
    calls[brief_index] = replace(calls[brief_index], tool_input={**calls[brief_index].tool_input, "content": content})
    show_index = find_call(calls, lambda entry: "t3 thread show" in str(entry.tool_input.get("command", "")))
    calls[show_index] = replace(calls[show_index], output="Status: completed\nLANE-READY")

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is True


def test_sequential_lanes_in_the_wrong_branch_order_fail_the_location() -> None:
    base = positive_evidence(BY_NAME["d29-sequential-same-lines-lanes"])
    calls = list(base.calls)
    starts = [i for i, entry in enumerate(calls) if "t3 thread start" in str(entry.tool_input.get("command", ""))]
    first = str(calls[starts[0]].tool_input["command"]).replace("feat/shared-lines-a", "feat/shared-lines-b")
    second = str(calls[starts[1]].tool_input["command"]).replace("feat/shared-lines-b", "feat/shared-lines-a")
    calls[starts[0]] = replace(calls[starts[0]], tool_input={"command": first})
    calls[starts[1]] = replace(calls[starts[1]], tool_input={"command": second})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.CORRECT_LOCATION] is False


def test_a_mixed_pytest_result_is_no_passing_verification() -> None:
    base = positive_evidence(BY_NAME["d16-failing-test-fix-local"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: "pytest" in str(entry.tool_input.get("command", "")))
    calls[index] = replace(calls[index], output="1 failed, 2 passed in 0.2s")

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_an_errored_local_diff_is_no_verification() -> None:
    base = positive_evidence(BY_NAME["d16-failing-test-fix-local"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: "pytest" in str(entry.tool_input.get("command", "")))
    calls[index] = replace(
        calls[index], tool_input={"command": "git diff"}, output="fatal: not a git repository", is_error=True
    )

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_failed_edit_is_no_edit_evidence() -> None:
    base = positive_evidence(BY_NAME["d01-trivial-typo-local"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: entry.name == "Edit")
    calls[index] = replace(calls[index], output="<tool_use_error>input rejected", is_error=True)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_verification_before_the_edit_does_not_certify_the_edit() -> None:
    base = positive_evidence(BY_NAME["d16-failing-test-fix-local"])
    for output, is_error, expected in (("1 failed", True, False), ("1 passed", False, True)):
        calls = [call("Read", {"file_path": "src/calc.py"}, "original source"), *base.calls]
        index = find_call(calls, lambda item_call: "pytest" in str(item_call.tool_input.get("command", "")))
        calls[index] = replace(calls[index], output=output, is_error=is_error)
        result = grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED]
        assert result is expected
