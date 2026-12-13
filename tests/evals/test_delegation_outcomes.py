"""Lane outcome contracts: blocked guard scope, negated blocked mentions, and corroborated ready evidence."""

from dataclasses import replace

from evals.delegation import grading, task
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
