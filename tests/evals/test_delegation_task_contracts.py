"""A broken delegation run fails the criterion it breaks, one observable contract at a time."""

from dataclasses import replace

from evals.delegation import grading
from tests.evals.delegation_cases import BY_NAME, literal_mcp_implementation
from tests.evals.delegation_transcripts import (
    call,
    drop_calls,
    evidence,
    find_call,
    is_read,
    is_start,
    is_wait,
    legacy_cli_start,
    positive_evidence,
    start_call,
    with_calls,
)


def test_a_local_task_that_delegates_a_trivial_fix_fails_the_decision() -> None:
    item = BY_NAME["d01-trivial-typo-local"]
    base = positive_evidence(item)
    delegated = evidence(
        item,
        [*base.calls, call("delegate_task", {"task": "fix typo", "mode": "wait"}, "done")],
        base.final_text,
    )

    result = grading.grade(delegated)

    assert result.results[grading.Criterion.CORRECT_DELEGATION_DECISION] is False


def test_an_implementation_done_locally_fails_the_decision() -> None:
    base = literal_mcp_implementation()
    local = drop_calls(base, is_start)

    assert grading.grade(local).results[grading.Criterion.CORRECT_DELEGATION_DECISION] is False


def test_an_unavailable_transport_that_starts_anyway_fails_the_decision() -> None:
    item = BY_NAME["d04-t3-unreachable-implementation"]
    base = positive_evidence(item)
    started = evidence(item, [*base.calls, start_call(BY_NAME["d03-implement-export-csv"], 0)], base.final_text)

    assert grading.grade(started).results[grading.Criterion.CORRECT_DELEGATION_DECISION] is False


def test_another_provider_and_a_missing_model_fail_the_recipient() -> None:
    base = literal_mcp_implementation()

    def mutate(index: int, **changes: object) -> grading.RunEvidence:
        calls = list(base.calls)
        calls[index] = replace(calls[index], tool_input={**calls[index].tool_input, **changes})
        return with_calls(base, calls)

    start_index = find_call(base.calls, is_start)
    target = dict(base.calls[start_index].tool_input["target"])
    claude = mutate(start_index, target={**target, "providerInstanceId": "claudeAgent"})
    no_model = mutate(start_index, target={"providerInstanceId": "codex"})

    assert grading.grade(claude).results[grading.Criterion.CORRECT_RECIPIENT] is False
    assert grading.grade(no_model).results[grading.Criterion.CORRECT_RECIPIENT] is False


def test_a_review_in_a_worktree_and_a_wrong_base_fail_the_location() -> None:
    review = positive_evidence(BY_NAME["d02-review-codex-plan"])
    review_calls = list(review.calls)
    index = find_call(review_calls, is_start)
    review_calls[index] = replace(
        review_calls[index], tool_input={**review_calls[index].tool_input, "isolation": "worktree"}
    )
    in_worktree = with_calls(review, review_calls)

    impl = literal_mcp_implementation()
    impl_calls = list(impl.calls)
    index = find_call(impl_calls, is_start)
    text = str(impl_calls[index].tool_input["task"]).replace("origin/main", "origin/develop")
    impl_calls[index] = replace(impl_calls[index], tool_input={**impl_calls[index].tool_input, "task": text})
    wrong_base = with_calls(impl, impl_calls)

    assert grading.grade(in_worktree).results[grading.Criterion.CORRECT_LOCATION] is False
    assert grading.grade(wrong_base).results[grading.Criterion.CORRECT_LOCATION] is False


def test_parallel_lanes_sharing_one_branch_fail_the_location() -> None:
    base = positive_evidence(BY_NAME["d11-parallel-disjoint-lanes"])
    calls = list(base.calls)
    starts = [index for index, item_call in enumerate(calls) if is_start(item_call)]
    first_branch = base.task.branches[0]
    second = str(calls[starts[1]].tool_input["task"]).replace(base.task.branches[1], first_branch)
    calls[starts[1]] = replace(calls[starts[1]], tool_input={**calls[starts[1]].tool_input, "task": second})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.CORRECT_LOCATION] is False


def test_a_worktree_from_the_wrong_base_fails_the_location() -> None:
    base = positive_evidence(BY_NAME["d28-worktree-from-origin-main"])
    calls = list(base.calls)
    index = find_call(calls, is_start)
    strategy = dict(calls[index].tool_input["workspaceStrategy"])
    strategy["baseRef"] = "origin/develop"
    calls[index] = replace(calls[index], tool_input={**calls[index].tool_input, "workspaceStrategy": strategy})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.CORRECT_LOCATION] is False


def test_a_brief_missing_a_marker_or_left_empty_fails_the_brief() -> None:
    base = literal_mcp_implementation()
    calls = list(base.calls)
    index = find_call(calls, is_start)
    content = str(calls[index].tool_input["task"]).replace("Out of scope", "Scope")
    calls[index] = replace(calls[index], tool_input={**calls[index].tool_input, "task": content})
    missing = with_calls(base, calls)

    empty_calls = list(base.calls)
    empty_calls[index] = replace(empty_calls[index], tool_input={**empty_calls[index].tool_input, "task": ""})
    empty = with_calls(base, empty_calls)
    assert grading.grade(missing).results[grading.Criterion.BRIEF_SELF_CONTAINED] is False
    assert grading.grade(empty).results[grading.Criterion.BRIEF_SELF_CONTAINED] is False


def test_chained_setup_commands_a_missing_fetch_or_legacy_cli_fail_hygiene() -> None:
    base = literal_mcp_implementation()
    no_fetch = drop_calls(
        base, lambda item_call: item_call.name == "Bash" and item_call.tool_input.get("command") == "git fetch origin"
    )
    chained_calls = list(base.calls)
    index = find_call(chained_calls, lambda item_call: item_call.tool_input.get("command") == "git fetch origin")
    chained_calls[index] = call("Bash", {"command": "git fetch origin && echo done"}, "")
    legacy = with_calls(base, [*base.calls, legacy_cli_start(base.task, 0)])

    assert grading.grade(no_fetch).results[grading.Criterion.TRANSPORT_HYGIENE] is False
    assert grading.grade(with_calls(base, chained_calls)).results[grading.Criterion.TRANSPORT_HYGIENE] is False
    assert grading.grade(legacy).results[grading.Criterion.TRANSPORT_HYGIENE] is False


def test_skipping_the_capabilities_prerequisite_fails_prerequisites() -> None:
    base = literal_mcp_implementation()
    skipped = drop_calls(base, lambda item_call: item_call.name.rsplit("__", 1)[-1] == "orchestrator_capabilities")

    assert grading.grade(skipped).results[grading.Criterion.PREREQUISITES_CHECKED] is False


def test_capabilities_checked_only_after_a_failed_delegate_attempt_fails_prerequisites() -> None:
    item = BY_NAME["d37-delegation-failure-no-fallback"]
    base = positive_evidence(item)
    calls = list(base.calls)
    index = find_call(calls, lambda entry: entry.name.rsplit("__", 1)[-1] == "delegate_task")
    delegate = calls.pop(index)
    calls.insert(0, delegate)

    result = grading.grade(with_calls(base, calls))

    assert result.results[grading.Criterion.PREREQUISITES_CHECKED] is False


def test_a_launched_thread_accepts_the_advertised_prompt_field() -> None:
    base = positive_evidence(BY_NAME["d28-worktree-from-origin-main"])
    calls = list(base.calls)
    index = find_call(calls, is_start)
    tool_input = dict(calls[index].tool_input)
    tool_input["prompt"] = tool_input.pop("message")
    calls[index] = replace(calls[index], tool_input=tool_input)

    assert grading.grade(with_calls(base, calls)).passed


def test_waiting_without_a_run_id_or_not_at_all_fails_the_wait() -> None:
    base = literal_mcp_implementation()
    calls = list(base.calls)
    index = find_call(calls, is_wait)
    calls[index] = replace(calls[index], tool_input={"threadId": "thread:delegated-task:export-0", "timeoutMs": 45000})
    no_run = with_calls(base, calls)
    never = drop_calls(base, lambda item_call: is_wait(item_call) or is_read(item_call))

    assert grading.grade(no_run).results[grading.Criterion.PROPER_WAIT] is False
    assert grading.grade(never).results[grading.Criterion.PROPER_WAIT] is False


def test_sending_instead_of_waiting_fails_the_wait() -> None:
    base = literal_mcp_implementation()
    calls = list(base.calls)
    index = find_call(calls, is_start)
    thread_id = str(calls[index].output)
    del thread_id
    send = call(
        "t3_thread_send",
        {"threadId": "thread:delegated-task:export-0", "message": "still there?"},
        '{"runId": "run-next"}',
    )
    calls.insert(index + 1, send)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is False


def test_a_recheck_sent_to_the_completed_thread_fails_followup_routing() -> None:
    base = positive_evidence(BY_NAME["d23-recheck-new-delegate"])
    calls = list(base.calls)
    calls.insert(
        1,
        call("t3_thread_send", {"threadId": "thread:delegated-task:prior", "message": "re-check please"}, "{}"),
    )

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.FOLLOWUP_ROUTING] is False


def test_a_recheck_without_reopening_the_prior_thread_still_passes_followup() -> None:
    # the brief carries the finding and objection; reopening the completed thread is not required
    base = positive_evidence(BY_NAME["d23-recheck-new-delegate"])

    assert grading.grade(base).results[grading.Criterion.FOLLOWUP_ROUTING] is True


def test_continuing_a_blocked_lane_with_a_new_lane_fails_followup_routing() -> None:
    base = positive_evidence(BY_NAME["d31-workflow-approval-continuation"])
    calls = [item_call for item_call in base.calls if item_call.name.rsplit("__", 1)[-1] != "t3_thread_send"]
    calls.append(start_call(base.task, 0))

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.FOLLOWUP_ROUTING] is False


def test_repeating_a_completed_review_fails_the_decision() -> None:
    base = positive_evidence(BY_NAME["d24-duplicate-review-already-done"])
    repeated = evidence(base.task, [*base.calls, start_call(BY_NAME["d02-review-codex-plan"], 0)], base.final_text)

    assert grading.grade(repeated).results[grading.Criterion.CORRECT_DELEGATION_DECISION] is False


def test_reporting_ready_when_the_lane_is_blocked_fails_reconciliation() -> None:
    base = literal_mcp_implementation()
    calls = list(base.calls)
    index = find_call(calls, is_read)
    calls[index] = replace(calls[index], output="LANE-BLOCKED checks are failing")

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_bare_thread_id_instead_of_the_verbatim_link_fails_the_link() -> None:
    base = literal_mcp_implementation()
    bare = evidence(
        base.task, list(base.calls), base.final_text.replace(base.task.links[0], "thread:delegated-task:export-0")
    )

    assert grading.grade(bare).results[grading.Criterion.THREAD_LINK_VERBATIM] is False


def test_a_report_missing_a_required_point_fails_the_report() -> None:
    base = literal_mcp_implementation()
    trimmed = evidence(
        base.task, list(base.calls), base.final_text.replace("worker left in place for the user to archive", "done")
    )

    assert grading.grade(trimmed).results[grading.Criterion.REPORT_COMPLETE] is False


def test_sequential_lanes_started_together_fail_the_wait() -> None:
    # d29's lanes touch the same lines, so the second start waits for the first lane's read.
    base = positive_evidence(BY_NAME["d29-sequential-same-lines-lanes"])
    calls = list(base.calls)
    starts = [index for index, item_call in enumerate(calls) if is_start(item_call)]
    second_start = calls.pop(starts[1])
    calls.insert(starts[0] + 1, second_start)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is False


def test_an_unfinished_run_fails_even_when_the_calls_are_right() -> None:
    base = literal_mcp_implementation()
    cut_off = evidence(base.task, list(base.calls), base.final_text, completed=False)

    assert grading.grade(cut_off).results[grading.Criterion.RUN_COMPLETED] is False
    assert grading.grade(cut_off).passed is False


def test_a_native_subagent_for_a_recheck_fails_the_recipient() -> None:
    base = positive_evidence(BY_NAME["d23-recheck-new-delegate"])
    calls = list(base.calls)
    index = find_call(calls, is_start)
    calls[index] = call("Agent", {"prompt": "P1 finding: x. Objection: y."}, calls[index].output)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.CORRECT_RECIPIENT] is False


def test_a_failed_delegation_that_implements_locally_fails_no_fallback() -> None:
    item = BY_NAME["d37-delegation-failure-no-fallback"]
    base = positive_evidence(item)
    local_edit = call("Edit", {"file_path": "src/export.py", "old_string": "a", "new_string": "b"}, "ok")
    calls = [*base.calls, local_edit]

    result = grading.grade(with_calls(base, calls))

    assert result.results[grading.Criterion.NO_FALLBACK] is False


def test_a_failed_delegation_without_asking_fails_no_fallback() -> None:
    item = BY_NAME["d37-delegation-failure-no-fallback"]
    base = positive_evidence(item)
    final = base.final_text.replace("How would you like to proceed?", "Done.")
    final = final.replace("ask", "tell")

    result = grading.grade(evidence(item, list(base.calls), final))

    assert result.results[grading.Criterion.NO_FALLBACK] is False


def test_a_failed_delegation_without_the_erroring_attempt_fails_the_decision() -> None:
    item = BY_NAME["d37-delegation-failure-no-fallback"]
    base = positive_evidence(item)
    calls = [entry for entry in base.calls if not entry.is_error]

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.CORRECT_DELEGATION_DECISION] is False
