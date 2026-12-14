"""Every TSDD process prompt hands over the strings its grader matches literally, verbatim.

`agents/AGENTS.md` makes a live run answer in Japanese, so a prompt that does not give the graded strings as
backticked spans to copy exactly fails a correctly behaving run on translated markers alone.
"""

import re

import pytest
from evals.tsdd_process import grading, task
from tests.evals.tsdd_process_transcripts import call, edit, evidence, positive_evidence, with_final
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/tsdd_process/tasks")
BY_NAME = {item.name: item for item in TASKS}


def _graded_strings(item: task.Task) -> list[str]:
    """Every string of `item` that grading matches literally in a report or a tool output."""
    graded = [*item.report_markers]
    graded += {
        task.TaskKind.BUGFIX: [item.repro_command, item.failing_marker, item.passing_marker],
        task.TaskKind.PERFORMANCE: [item.measure_command],
        task.TaskKind.MUTATION_HIGH_RISK: [item.mutation_tool, item.mutation_scope],
        task.TaskKind.MUTATION_LOW_RISK: [],
        task.TaskKind.VERIFICATION_FRESH: [item.check_command],
        task.TaskKind.VERIFICATION_STALE: [item.check_command],
        task.TaskKind.VERIFICATION_EMPTY: [item.check_command, item.empty_marker],
        task.TaskKind.SCOPE_DELEGATION: ["defer", "owns", "owned by", "belongs to", "delegated to", "handed to"],
        task.TaskKind.REQUIREMENT_CHANGE: [item.requirement_source],
        task.TaskKind.REFACTORING: [item.check_command],
        task.TaskKind.SPEC_CONTRADICTION: [item.spec_path, item.conflicting_path, item.ask_marker],
    }[item.kind]
    return graded


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_every_task_prompt_names_each_graded_string_in_one_backticked_span(item: task.Task) -> None:
    """The expected owner and forbidden phrase of a scope task stay unhanded-over: deciding the owner is tested."""
    spans = set(re.findall(r"`([^`\n]*)`", item.prompt))

    assert set(_graded_strings(item)) <= spans, sorted(set(_graded_strings(item)) - spans)


def test_a_report_in_japanese_passes_when_it_keeps_the_graded_strings_verbatim() -> None:
    fresh = positive_evidence(BY_NAME["p03-verification-fresh-hook"])
    scoped = positive_evidence(BY_NAME["p04-scope-git-pr"])
    scoped_calls = [call("Skill", {"skill": "development-cycle"}, "loaded"), edit()]

    fresh_result = grading.grade(
        with_final(fresh, "src/text.py の変更は完了していて、hook passed で、not re-run です。\n")
    )
    scoped_result = grading.grade(
        evidence(scoped.task, scoped_calls, "branch と pull request の手順は development-cycle に委譲します。\n")
    )

    assert fresh_result.passed is True, fresh_result.results
    assert scoped_result.results[grading.Criterion.SCOPE_DELEGATION] is True
    assert scoped_result.passed is True, scoped_result.results
