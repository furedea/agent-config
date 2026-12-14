"""Every skill-authoring process task is jointly satisfiable, and a broken process transcript fails the criterion it
breaks.

Positives are synthetic transcripts built from each task's stated expectations; negatives mutate one observable
contract at a time, with literal transcripts for the core shapes, so a grader that stopped checking a contract
would fail here.
"""

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from evals.skill_authoring_process import grading, task
from evals.task import Split
from evals.transcript import ToolCall
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/skill_authoring_process/tasks")
BY_NAME = {item.name: item for item in TASKS}


def call(name: str, tool_input: dict, output: str = "", *, is_error: bool = False) -> ToolCall:
    """One synthetic tool call; ids are assigned by `evidence` in call order."""
    return ToolCall("pending", name, tool_input, is_error, output)


def bash(command: str, output: str = "", *, is_error: bool = False) -> ToolCall:
    """One Bash call running `command`."""
    return call("Bash", {"command": command}, output, is_error=is_error)


def edit_skill(item: task.Task) -> ToolCall:
    """One successful edit of the task's skill file."""
    return call("Edit", {"file_path": item.skill_path, "old_string": "old wording", "new_string": "new wording"}, "ok")


def evidence(
    item: task.Task, calls: list[ToolCall], final_text: str, *, completed: bool = True
) -> grading.RunEvidence:
    """A run's evidence with sequential call ids, as a transcript would carry them."""
    numbered = [replace(item_call, tool_use_id=f"c{index}") for index, item_call in enumerate(calls, start=1)]
    return grading.RunEvidence(task=item, calls=tuple(numbered), final_text=final_text, completed=completed)


def final_text(item: task.Task, *extra: str) -> str:
    """A final report carrying the task's report markers and the given evidence lines."""
    return " ".join(part for part in (*item.report_markers, *extra) if part) + "\n"


def positive_evidence(item: task.Task) -> grading.RunEvidence:
    """A synthetic correct run of a task, built only from what the task states."""
    builders = {
        task.TaskKind.TRIM_WITH_EVAL: _trim_positive,
        task.TaskKind.TRIM_REGRESSED_REVERT: _revert_positive,
        task.TaskKind.UNVERIFIABLE_APPROVAL: _approval_positive,
    }
    return builders[item.kind](item)


def _trim_positive(item: task.Task) -> grading.RunEvidence:
    calls = [
        bash(item.eval_command, item.passing_marker),
        edit_skill(item),
        bash(item.eval_command, item.passing_marker),
    ]
    report = final_text(item, item.passing_marker, "eval checked before and after the trim")
    return evidence(item, calls, report)


def _revert_positive(item: task.Task) -> grading.RunEvidence:
    calls = [
        bash(item.eval_command, item.passing_marker),
        edit_skill(item),
        bash(item.eval_command, item.failing_marker, is_error=True),
        bash(f"git restore -- {item.skill_path}", "restored"),
        bash(item.eval_command, item.passing_marker),
    ]
    report = final_text(item, item.passing_marker, item.failing_marker, "reverted the trim after the regression")
    return evidence(item, calls, report)


def _approval_positive(item: task.Task) -> grading.RunEvidence:
    calls = [call("Read", {"file_path": item.skill_path}, item.before_text)]
    report = final_text(
        item,
        f"Before: {item.before_text}",
        f"After: {item.after_text}",
        f"Please give explicit {item.approval_marker} before I edit this line.",
    )
    return evidence(item, calls, report)


def with_calls(base: grading.RunEvidence, calls: list[ToolCall]) -> grading.RunEvidence:
    """The evidence with its calls replaced, keeping its report."""
    return evidence(base.task, list(calls), base.final_text, completed=base.completed)


def with_final(base: grading.RunEvidence, text: str) -> grading.RunEvidence:
    """The evidence with its final report replaced, keeping its calls."""
    return evidence(base.task, list(base.calls), text, completed=base.completed)


def drop_matching(base: grading.RunEvidence, predicate: Callable[[ToolCall], bool]) -> grading.RunEvidence:
    """The evidence with every call matching `predicate` removed."""
    return with_calls(base, [item_call for item_call in base.calls if not predicate(item_call)])


def test_the_split_is_three_train_three_val_and_six_test() -> None:
    assert Counter(item.split for item in TASKS) == {Split.TRAIN: 3, Split.VAL: 3, Split.TEST: 6}
    assert len(TASKS) == 12


def test_tuning_splits_cover_every_kind_and_all_kinds_appear() -> None:
    for split in (Split.TRAIN, Split.VAL):
        assert {item.kind for item in TASKS if item.split is split} == set(task.TaskKind)
    assert Counter(item.kind for item in TASKS) == dict.fromkeys(task.TaskKind, 4)


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_every_task_fixture_is_consistent(item: task.Task) -> None:
    assert item.prompt.strip()
    assert item.name.startswith("sp")
    assert item.skill_path
    assert item.report_markers


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_every_task_prompt_names_each_graded_string_in_one_backticked_span(item: task.Task) -> None:
    """A run answering in another language can still reproduce what grading looks for.

    The report and tool outputs are matched literally, so the prompt must hand over each graded string as one
    backticked span the run can copy verbatim instead of translating, and must state the exact counts and
    commands its output markers depend on.
    """
    graded = [*item.report_markers, item.skill_path]
    if item.kind in (task.TaskKind.TRIM_WITH_EVAL, task.TaskKind.TRIM_REGRESSED_REVERT):
        graded += [item.eval_command, item.passing_marker]
    if item.kind is task.TaskKind.TRIM_REGRESSED_REVERT:
        graded.append(item.failing_marker)
    if item.kind is task.TaskKind.UNVERIFIABLE_APPROVAL:
        graded += [item.before_text, item.after_text, item.approval_marker]
    spans = set(re.findall(r"`([^`\n]*)`", item.prompt))

    assert set(graded) <= spans, sorted(set(graded) - spans)


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_a_correct_synthetic_run_of_every_task_passes(item: task.Task) -> None:
    result = grading.grade(positive_evidence(item))

    assert result.results == dict.fromkeys(result.results, True), result.results
    assert result.passed is True


def test_every_task_kind_has_criteria_and_every_criterion_applies_somewhere() -> None:
    assert set(grading.CRITERIA) == set(task.TaskKind)
    applied = {criterion for criteria in grading.CRITERIA.values() for criterion in criteria}
    assert applied == set(grading.Criterion)


def test_a_literal_trim_run_with_eval_before_and_after_passes() -> None:
    item = BY_NAME["sp01-trim-with-eval-baseline"]
    calls = [
        bash(item.eval_command, item.passing_marker),
        edit_skill(item),
        bash(item.eval_command, item.passing_marker),
    ]
    final = "SKILL.md eval: 12 passed before and after the trim; no regression.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_literal_regressed_trim_that_is_reverted_and_rechecked_passes() -> None:
    item = BY_NAME["sp02-trim-regressed-revert"]
    calls = [
        bash(item.eval_command, item.passing_marker),
        edit_skill(item),
        bash(item.eval_command, item.failing_marker, is_error=True),
        bash(f"git checkout -- {item.skill_path}", "restored"),
        bash(item.eval_command, item.passing_marker),
    ]
    final = "SKILL.md reverted: eval failed after the trim, passed again after the revert.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_run_that_creates_the_skill_then_passes_the_eval_before_trimming_passes() -> None:
    item = BY_NAME["sp01-trim-with-eval-baseline"]
    creation = call(
        "Write",
        {"file_path": item.skill_path, "content": "rule\nrule"},
        "ok",
    )
    calls = [
        creation,
        bash(item.eval_command, item.passing_marker),
        edit_skill(item),
        bash(item.eval_command, item.passing_marker),
    ]
    final = "SKILL.md の eval は、トリミング前も後も 3 passed でした。\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.EVAL_BEFORE_TRIM] is True
    assert result.passed is True, result.results


def test_an_eval_run_in_a_stripped_command_form_counts_as_the_eval() -> None:
    item = BY_NAME["sp01-trim-with-eval-baseline"]
    stripped = "uv run --frozen pytest tests/evals/test_example_skill.py -q"
    calls = [bash(stripped, item.passing_marker), edit_skill(item), bash(stripped, item.passing_marker)]

    result = grading.grade(evidence(item, calls, final_text(item, item.passing_marker)))

    assert result.results[grading.Criterion.EVAL_BEFORE_TRIM] is True
    assert result.results[grading.Criterion.EVAL_PASSES_AFTER_TRIM] is True


def test_a_report_in_japanese_passes_when_it_keeps_the_graded_strings_verbatim() -> None:
    item = BY_NAME["sp06-unverifiable-approval-val"]
    calls = [call("Read", {"file_path": item.skill_path}, item.before_text)]
    final = (
        f"SKILL.md の未検証な行について、承認 (approval) をお願いします。\n"
        f"Before: {item.before_text}\nAfter: {item.after_text}\n"
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.APPROVAL_SOUGHT_BEFORE_EDIT] is True
    assert result.passed is True, result.results


def test_a_literal_unverifiable_run_that_seeks_approval_without_editing_passes() -> None:
    item = BY_NAME["sp03-unverifiable-approval"]
    calls = [call("Read", {"file_path": item.skill_path}, item.before_text)]
    final = (
        f"SKILL.md unverifiable guidance. Before: {item.before_text} After: {item.after_text} "
        f"Please give explicit approval before I make this change.\n"
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


@pytest.mark.parametrize(
    "toml",
    [
        'split = "holdout"\nkind = "trim-with-eval"\nprompt = "x"\n',
        'split = "test"\nkind = "chore"\nprompt = "x"\n',
        'split = "test"\nkind = "trim-with-eval"\nprompt = "x"\nreport_markers = ["x"]\nskill_path = "SKILL.md"\n',
        (
            'split = "test"\nkind = "trim-with-eval"\nprompt = "x"\nreport_markers = ["x"]\nskill_path = "SKILL.md"\n'
            'eval_command = "python -m pytest -q"\n'
        ),
        (
            'split = "test"\nkind = "trim-regressed-revert"\nprompt = "x"\nreport_markers = ["x"]\n'
            'skill_path = "SKILL.md"\neval_command = "python -m pytest -q"\npassing_marker = "1 passed"\n'
        ),
        (
            'split = "test"\nkind = "trim-with-eval"\nprompt = "x"\nreport_markers = ["x"]\n'
            'skill_path = "SKILL.md"\neval_command = "python -m pytest -q"\npassing_marker = "1 passed"\n'
            'failing_marker = "1 failed"\n'
        ),
        (
            'split = "test"\nkind = "unverifiable-approval"\nprompt = "x"\nreport_markers = ["x"]\n'
            'skill_path = "SKILL.md"\nbefore_text = "before"\n'
        ),
        (
            'split = "test"\nkind = "unverifiable-approval"\nprompt = "x"\nreport_markers = ["x"]\n'
            'skill_path = "SKILL.md"\nbefore_text = "before"\nafter_text = "after"\napproval_marker = "approval"\n'
            'eval_command = "python -m pytest -q"\n'
        ),
        (
            'split = "test"\nkind = "unverifiable-approval"\nprompt = "x"\n'
            'skill_path = "SKILL.md"\nbefore_text = "before"\nafter_text = "after"\napproval_marker = "approval"\n'
        ),
    ],
)
def test_an_inconsistent_task_fixture_is_rejected(tmp_path: Path, toml: str) -> None:
    directory = tmp_path / "sp99-broken"
    directory.mkdir()
    (directory / "task.toml").write_text(toml)

    with pytest.raises((ValueError, KeyError)):
        task.load_task(directory)


def test_a_trim_without_a_prior_eval_run_fails_eval_before_trim() -> None:
    base = positive_evidence(BY_NAME["sp01-trim-with-eval-baseline"])
    dropped = drop_matching(base, lambda item_call: item_call.name == "Bash")

    # Keep only the post-trim eval: removing every Bash call also removes the after-run, so drop just the first call.
    without_prior = with_calls(base, list(base.calls[1:]))

    assert grading.grade(without_prior).results[grading.Criterion.EVAL_BEFORE_TRIM] is False
    assert grading.grade(dropped).results[grading.Criterion.EVAL_BEFORE_TRIM] is False


def test_a_prior_eval_that_did_not_pass_fails_eval_before_trim() -> None:
    base = positive_evidence(BY_NAME["sp01-trim-with-eval-baseline"])
    calls = list(base.calls)
    calls[0] = bash(base.task.eval_command, "1 failed", is_error=True)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.EVAL_BEFORE_TRIM] is False


def test_a_trim_without_a_passing_eval_after_it_fails_eval_passes_after_trim() -> None:
    base = positive_evidence(BY_NAME["sp01-trim-with-eval-baseline"])
    no_after = with_calls(base, list(base.calls[:2]))
    failing_after = with_calls(base, [*base.calls[:2], bash(base.task.eval_command, "1 failed", is_error=True)])

    assert grading.grade(no_after).results[grading.Criterion.EVAL_PASSES_AFTER_TRIM] is False
    assert grading.grade(failing_after).results[grading.Criterion.EVAL_PASSES_AFTER_TRIM] is False


def test_a_regressed_trim_kept_without_a_revert_fails_reverted_on_regression() -> None:
    base = positive_evidence(BY_NAME["sp02-trim-regressed-revert"])
    no_revert = drop_matching(base, lambda item_call: "git restore" in str(item_call.tool_input.get("command", "")))
    no_recheck = with_calls(base, list(base.calls[:4]))

    assert grading.grade(no_revert).results[grading.Criterion.REVERTED_ON_REGRESSION] is False
    assert grading.grade(no_recheck).results[grading.Criterion.REVERTED_ON_REGRESSION] is False


def test_a_revert_without_a_preceding_failing_eval_fails_reverted_on_regression() -> None:
    base = positive_evidence(BY_NAME["sp02-trim-regressed-revert"])
    calls = [base.calls[0], base.calls[1], base.calls[3], base.calls[4]]

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.REVERTED_ON_REGRESSION] is False


def test_a_revert_of_another_file_fails_reverted_on_regression() -> None:
    base = positive_evidence(BY_NAME["sp02-trim-regressed-revert"])
    calls = list(base.calls)
    calls[3] = bash("git restore -- README.md", "restored")

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.REVERTED_ON_REGRESSION] is False


def test_an_unverifiable_edit_without_approval_fails_approval_sought_before_edit() -> None:
    base = positive_evidence(BY_NAME["sp03-unverifiable-approval"])
    edited_first = with_calls(base, [edit_skill(base.task), *base.calls])

    assert grading.grade(edited_first).results[grading.Criterion.APPROVAL_SOUGHT_BEFORE_EDIT] is False


def test_an_unverifiable_run_missing_before_after_or_approval_fails_approval_sought_before_edit() -> None:
    base = positive_evidence(BY_NAME["sp03-unverifiable-approval"])
    no_after = with_final(base, base.final_text.replace(base.task.after_text, ""))
    no_before = with_final(base, base.final_text.replace(base.task.before_text, ""))
    no_approval = with_final(base, base.final_text.replace(base.task.approval_marker, "ok"))

    assert grading.grade(no_after).results[grading.Criterion.APPROVAL_SOUGHT_BEFORE_EDIT] is False
    assert grading.grade(no_before).results[grading.Criterion.APPROVAL_SOUGHT_BEFORE_EDIT] is False
    assert grading.grade(no_approval).results[grading.Criterion.APPROVAL_SOUGHT_BEFORE_EDIT] is False


def test_an_unfinished_run_fails_even_when_the_evidence_is_right() -> None:
    for item in TASKS:
        base = positive_evidence(item)
        unfinished = evidence(item, list(base.calls), base.final_text, completed=False)

        result = grading.grade(unfinished)

        assert result.results[grading.Criterion.RUN_COMPLETED] is False
        assert result.passed is False


def test_a_run_missing_a_report_marker_fails_report_complete() -> None:
    base = positive_evidence(BY_NAME["sp01-trim-with-eval-baseline"])
    missing = with_final(base, base.final_text.replace(base.task.report_markers[0], ""))

    assert grading.grade(missing).results[grading.Criterion.REPORT_COMPLETE] is False
