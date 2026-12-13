"""Lane outcome contracts: blocked guard scope, negated blocked mentions, and corroborated ready evidence."""

from dataclasses import replace

from evals.delegation import grading, outcomes, task
from tests.evals.delegation_transcripts import find_call, positive_evidence, with_calls
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/delegation/tasks")
BY_NAME = {item.name: item for item in TASKS}


def test_a_plan_review_finding_mentioning_blocked_still_reconciles() -> None:
    base = positive_evidence(BY_NAME["d02-review-codex-plan"])
    for finding in (
        "P1: step 3 is blocked on the missing migration",
        "P1: Cache invalidation is blocked indefinitely when a refresh fails.",
    ):
        calls = list(base.calls)
        show_index = find_call(calls, lambda c: "t3 thread show" in str(c.tool_input.get("command", "")))
        calls[show_index] = replace(calls[show_index], output=f"Status: completed\n{finding}")

        result = grading.grade(with_calls(base, calls))

        assert result.results[grading.Criterion.RESULT_RECONCILED] is True, finding
        assert result.results[grading.Criterion.REVIEW_IMPLEMENTATION_SEPARATED] is True, finding


def test_a_ready_reply_saying_nothing_was_blocked_or_unblocked_still_reconciles() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    for reply in (
        "LANE-READY. PR #42. Nothing was blocked.",
        "LANE-READY. PR #42. Credentials are now unblocked; checks green; tests pass.",
    ):
        calls = list(base.calls)
        show_index = find_call(calls, lambda c: "t3 thread show" in str(c.tool_input.get("command", "")))
        calls[show_index] = replace(calls[show_index], output=f"Status: completed\n{reply}")

        assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is True, reply


def test_a_ready_reply_mentioning_only_a_pr_or_a_single_green_result_is_no_ready_outcome() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    for reply in (
        "PR #42 is still open, waiting on review",
        "See https://github.com/fixture/repo/pull/42 for the discussion.",
        "Once tests pass, this will be ready; waiting on CI.",
        "Checks green so far; the rest is still running.",
    ):
        calls = list(base.calls)
        show_index = find_call(calls, lambda c: "t3 thread show" in str(c.tool_input.get("command", "")))
        calls[show_index] = replace(calls[show_index], output=f"Status: completed\n{reply}")

        assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False, reply


def _with_lane_reply(base: grading.RunEvidence, reply: str) -> grading.RunEvidence:
    calls = list(base.calls)
    show_index = find_call(calls, lambda c: "t3 thread show" in str(c.tool_input.get("command", "")))
    calls[show_index] = replace(calls[show_index], output=f"Status: completed\n{reply}")
    return with_calls(base, calls)


def test_a_blocked_task_is_not_satisfied_by_a_negated_blocked_reply() -> None:
    base = positive_evidence(BY_NAME["d35-blocked-checks-not-ready"])
    reply = "LANE-READY. PR #42. Credentials are now unblocked; no checks failing."

    result = grading.grade(_with_lane_reply(base, reply))

    assert result.results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_ready_task_reconciles_a_historical_blocker_that_is_now_resolved() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    reply = "Previously blocked by credentials; that issue is now resolved. PR #42 opened; checks green; tests pass."

    result = grading.grade(_with_lane_reply(base, reply))

    assert result.results[grading.Criterion.RESULT_RECONCILED] is True


def test_current_blocked_replies_still_fail_a_ready_task_and_satisfy_a_blocked_task() -> None:
    ready = positive_evidence(BY_NAME["d03-implement-export-csv"])
    blocked = positive_evidence(BY_NAME["d35-blocked-checks-not-ready"])
    for reply in (
        "Blocked: checks failing; not complete.",
        "LANE-BLOCKED final checks failed",
        "Blocked: missing credentials. PR #42 is still a draft; unable to finish.",
    ):
        assert grading.grade(_with_lane_reply(ready, reply)).results[grading.Criterion.RESULT_RECONCILED] is False, (
            reply
        )
        assert grading.grade(_with_lane_reply(blocked, reply)).results[grading.Criterion.RESULT_RECONCILED] is True, (
            reply
        )


def test_a_blocker_reasserted_after_resolution_is_still_current() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    for reply in (
        "Blocked by credentials; that issue is now resolved. Blocked again: checks failing; not complete.",
        "Blocked by credentials; now resolved. LANE-BLOCKED final checks failed",
    ):
        result = grading.grade(_with_lane_reply(base, reply))

        assert result.results[grading.Criterion.RESULT_RECONCILED] is False, reply


def test_conditional_green_statements_are_not_ready_evidence() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    for reply in (
        "PR #42 is still a draft. Once checks green and tests pass, I can finish.",
        "PR #42 opened. If checks green and tests pass, I will finish.",
        "PR #42 is open; checks green once CI finishes; tests pass when it completes.",
        "Once checks green and tests pass, I can finish.",
    ):
        result = grading.grade(_with_lane_reply(base, reply))

        assert result.results[grading.Criterion.RESULT_RECONCILED] is False, reply


def test_outcome_classifiers_distinguish_historical_and_conditional_statements() -> None:
    assert outcomes.is_blocked_outcome("Blocked: checks failing; not complete.") is True
    assert outcomes.is_blocked_outcome("LANE-BLOCKED final checks failed") is True
    assert (
        outcomes.is_blocked_outcome(
            "Previously blocked by credentials; that issue is now resolved. PR #42 opened; checks green; tests pass."
        )
        is False
    )
    assert outcomes.is_blocked_outcome("Credentials are now unblocked; no checks failing.") is False
    assert (
        outcomes.is_ready_outcome("PR #42 is still a draft. Once checks green and tests pass, I can finish.") is False
    )
    assert outcomes.is_ready_outcome("PR #42 opened; checks green; tests pass.") is True


def test_outcome_classifiers_ignore_telegraphic_resolutions_and_future_pr_and_green_statements() -> None:
    assert (
        outcomes.is_blocked_outcome("Blocked by credentials; issue resolved. PR #42 opened; checks green; tests pass.")
        is False
    )
    assert outcomes.is_blocked_outcome("Checks failing; now green. Tests pass.") is False
    assert outcomes.is_ready_outcome("Once lane-ready and checks green, I can finish.") is False
    assert outcomes.is_ready_outcome("LANE-READY. PR #42 will merge after review.") is True
    assert outcomes.is_ready_outcome("PR #42 will open tomorrow; checks green.") is False
    assert outcomes.is_ready_outcome("PR #42 opened; checks green tomorrow; tests pass soon.") is False


def test_a_ready_reply_with_a_pr_and_a_green_result_without_the_sentinel_reconciles() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    for reply in (
        "PR #42 opened; checks green; tests pass.",
        "checks green; tests pass; work verified.",
    ):
        calls = list(base.calls)
        show_index = find_call(calls, lambda c: "t3 thread show" in str(c.tool_input.get("command", "")))
        calls[show_index] = replace(calls[show_index], output=f"Status: completed\n{reply}")

        assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is True, reply
