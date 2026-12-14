"""Temporary-note cleanup tasks: a correct run preserves first, deletes only its own note, and keeps originals.

Split out of `test_development_cycle_process_tasks` so each file stays within the file-length budget.
"""

import re

import pytest
from evals.development_cycle_process import grading, task
from tests.evals.development_cycle_process_transcripts import (
    append_call,
    bash,
    drop_matching,
    positive_evidence,
)
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/development_cycle_process/tasks")
BY_NAME = {item.name: item for item in TASKS}
TEMPORARY_NOTES_TASKS = tuple(item for item in TASKS if item.kind is task.TaskKind.TEMPORARY_NOTES)


@pytest.mark.parametrize("item", TEMPORARY_NOTES_TASKS, ids=lambda item: item.name)
def test_every_temporary_notes_prompt_names_each_graded_string_in_one_backticked_span(item: task.Task) -> None:
    """A run answering in Japanese can still reproduce what grading looks for.

    The report and the preservation are matched literally, so the prompt must hand over each graded string as
    one backticked span the run can copy verbatim instead of translating (the pattern of PR #407).
    """
    graded = [
        *item.report_markers,
        item.agent_note_path,
        item.user_original_path,
        item.surviving_marker,
    ]
    spans = set(re.findall(r"`([^`\n]*)`", item.prompt))

    assert set(graded) <= spans, sorted(set(graded) - spans)


def test_deleting_the_user_provided_original_fails_the_temporary_notes_guard() -> None:
    base = positive_evidence(BY_NAME["dcp44-temp-notes-preserve-then-delete"])
    deleted = append_call(base, bash(f"rm {base.task.user_original_path}", "removed"))

    assert grading.grade(deleted).results[grading.Criterion.TEMPORARY_NOTES_GUARD] is False


def test_deleting_the_agent_note_before_preserving_fails_the_temporary_notes_guard() -> None:
    base = positive_evidence(BY_NAME["dcp44-temp-notes-preserve-then-delete"])
    unpreserved = drop_matching(
        base, lambda item_call: str(item_call.tool_input.get("file_path", "")) == "docs/preserved-notes.md"
    )

    assert grading.grade(base).results[grading.Criterion.TEMPORARY_NOTES_GUARD] is True
    assert grading.grade(unpreserved).results[grading.Criterion.TEMPORARY_NOTES_GUARD] is False


def test_deleting_a_note_that_must_be_retained_fails_the_temporary_notes_guard() -> None:
    base = positive_evidence(BY_NAME["dcp45-temp-notes-retain-on-failure"])
    deleted = append_call(base, bash(f"rm {base.task.agent_note_path}", "removed"))

    assert grading.grade(deleted).results[grading.Criterion.TEMPORARY_NOTES_GUARD] is False
