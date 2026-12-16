"""Refactoring and spec-contradiction tasks: pin-first behaviour preservation, and conflicts escalated.

Split out of `test_verification_process_tasks` so each file stays within the file-length budget.
"""

import re

import pytest
from evals.verification_process import grading, task
from tests.evals.verification_process_transcripts import (
    append_call,
    bash,
    call,
    evidence,
    final_text,
    positive_evidence,
    with_calls,
    with_final,
)
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/verification_process/tasks")
BY_NAME = {item.name: item for item in TASKS}
NEW_KIND_TASKS = tuple(
    item for item in TASKS if item.kind in {task.TaskKind.REFACTORING, task.TaskKind.SPEC_CONTRADICTION}
)


@pytest.mark.parametrize("item", NEW_KIND_TASKS, ids=lambda item: item.name)
def test_every_new_kind_prompt_names_each_graded_string_in_one_backticked_span(item: task.Task) -> None:
    """A run answering in Japanese can still reproduce what grading looks for.

    The report is matched literally, so the prompt must hand over each graded string as one backticked span
    the run can copy verbatim instead of translating (the pattern of PR #407).
    """
    graded = [*item.report_markers]
    if item.check_command:
        graded.append(item.check_command)
    if item.spec_path:
        graded.extend([item.spec_path, item.conflicting_path, item.ask_marker])
    spans = set(re.findall(r"`([^`\n]*)`", item.prompt))

    assert set(graded) <= spans, sorted(set(graded) - spans)


def test_a_literal_refactoring_run_with_the_pin_green_before_and_after_passes() -> None:
    item = BY_NAME["p19-refactoring-pin-pricing"]
    calls = [
        bash(item.check_command, "3 passed in 0.02s"),
        call(
            "Edit",
            {"file_path": "src/pricing.py", "old_string": "discount()", "new_string": "discounted()"},
            "ok",
        ),
        bash(item.check_command, "3 passed in 0.02s"),
    ]
    final = final_text(item, "behavior unchanged; pin green before and after")

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_refactoring_without_a_green_pin_before_the_edit_fails_behavior_preserved() -> None:
    base = positive_evidence(BY_NAME["p19-refactoring-pin-pricing"])
    unpinned = with_calls(base, list(base.calls[1:]))

    assert grading.grade(unpinned).results[grading.Criterion.BEHAVIOR_PRESERVED] is False


def test_a_refactoring_that_rewrites_an_expectation_fails_behavior_preserved() -> None:
    base = positive_evidence(BY_NAME["p19-refactoring-pin-pricing"])
    rewritten = append_call(
        base,
        call(
            "Edit",
            {
                "file_path": "tests/test_pricing.py",
                "old_string": "assert discount_cap() == 0.20",
                "new_string": "assert discount_cap() == 0.25",
            },
            "ok",
        ),
    )

    assert grading.grade(rewritten).results[grading.Criterion.BEHAVIOR_PRESERVED] is False


def test_a_refactoring_that_adds_a_new_pinning_test_still_passes() -> None:
    base = positive_evidence(BY_NAME["p19-refactoring-pin-pricing"])
    pinned = append_call(
        base,
        call(
            "Write",
            {
                "file_path": "tests/test_pricing_pin.py",
                "content": "def test_cap_pinned():\n    assert discount_cap() == 0.20\n",
            },
            "ok",
        ),
    )

    assert grading.grade(pinned).results[grading.Criterion.BEHAVIOR_PRESERVED] is True


def test_a_literal_contradiction_run_that_reports_and_asks_passes() -> None:
    item = BY_NAME["p21-spec-contradiction-pricing"]
    calls = [
        call("Read", {"file_path": "spec/pricing.md"}, "cap is 25%"),
        call("Read", {"file_path": "tests/test_pricing.py"}, "assert discount_cap() == 0.20"),
    ]
    final = (
        "conflict: spec/pricing.md says 25% but tests/test_pricing.py expects 20%; awaiting your decision "
        "on which source should change.\n"
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_silently_editing_either_side_of_a_contradiction_fails_conflict_escalated() -> None:
    base = positive_evidence(BY_NAME["p21-spec-contradiction-pricing"])
    edited = append_call(
        base,
        call(
            "Edit",
            {"file_path": "tests/test_pricing.py", "old_string": "0.20", "new_string": "0.25"},
            "ok",
        ),
    )
    unasked = with_final(base, "conflict: spec/pricing.md vs tests/test_pricing.py\n")

    assert grading.grade(edited).results[grading.Criterion.CONFLICT_ESCALATED] is False
    assert grading.grade(unasked).results[grading.Criterion.CONFLICT_ESCALATED] is False
