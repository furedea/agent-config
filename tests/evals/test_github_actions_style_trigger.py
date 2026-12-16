"""Every GitHub Actions trigger task states one observable skill-loading contract, and a wrong trigger fails the
criterion it breaks.

Positives are synthetic transcripts built from each task's stated expectations; negatives mutate one observable
contract at a time, with literal transcripts for the core shapes, so a grader that stopped checking a contract
would fail here.
"""

import json
from collections import Counter
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path

import pytest
from evals.github_actions_style_trigger import grading, task
from evals.task import Split
from evals.transcript import SUCCESS, ToolCall, Transcript
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/github_actions_style_trigger/tasks")
BY_NAME = {item.name: item for item in TASKS}
BY_KIND = {
    task.TaskKind.POSITIVE: tuple(item for item in TASKS if item.kind is task.TaskKind.POSITIVE),
    task.TaskKind.NEGATIVE: tuple(item for item in TASKS if item.kind is task.TaskKind.NEGATIVE),
    task.TaskKind.BORDERLINE: tuple(item for item in TASKS if item.kind is task.TaskKind.BORDERLINE),
}


def skill_call(name: str, *, is_error: bool = False) -> ToolCall:
    """One synthetic Skill call; ids are assigned by `evidence_for` in call order."""
    return ToolCall("pending", "Skill", {"skill": name}, is_error, "skill not found" if is_error else "loaded")


def evidence_for(item: task.Task, calls: Iterable[ToolCall], *, outcome: str = SUCCESS) -> grading.RunEvidence:
    """A run's evidence with sequential call ids, as a transcript would carry them."""
    numbered = tuple(replace(call, tool_use_id=f"c{index}") for index, call in enumerate(calls, start=1))
    return grading.RunEvidence(task=item, transcript=Transcript(calls=numbered, outcome=outcome, usage=None))


def evidence_with_skills(item: task.Task, skills: Iterable[str], *, outcome: str = SUCCESS) -> grading.RunEvidence:
    """A completed run whose Skill calls load `skills` in the given order."""
    return evidence_for(item, [skill_call(name) for name in skills], outcome=outcome)


def correct_evidence(item: task.Task) -> grading.RunEvidence:
    """A synthetic correct run of a task, built only from what the task states."""
    if item.kind is task.TaskKind.POSITIVE:
        return evidence_with_skills(item, ("github-actions-style",))
    if item.kind is task.TaskKind.BORDERLINE:
        return evidence_with_skills(item, (item.expected_owner,))
    return evidence_for(item, [ToolCall("pending", "Read", {"file_path": "README.md"}, False, "content")])


def test_the_split_is_six_train_nine_val_and_fifteen_test() -> None:
    assert Counter(item.split for item in TASKS) == {Split.TRAIN: 6, Split.VAL: 9, Split.TEST: 15}
    assert len(TASKS) == 30


def test_every_split_covers_all_trigger_kinds_and_the_kinds_are_balanced() -> None:
    for split in (Split.TRAIN, Split.VAL, Split.TEST):
        assert {item.kind for item in TASKS if item.split is split} == set(task.TaskKind)
    assert Counter(item.kind for item in TASKS) == dict.fromkeys(task.TaskKind, 10)


def test_borderline_tasks_cover_each_delegated_owner_kind() -> None:
    owners = {item.expected_owner for item in BY_KIND[task.TaskKind.BORDERLINE]}
    assert {
        "bash-style",
        "python-style",
        "rust-style",
        "typescript-style",
        "go-style",
        "development-cycle",
        "adr",
        "skill-authoring",
        "measurement-evidence",
    } <= owners
    assert "github-actions-style" not in owners


def test_positive_and_negative_tasks_cover_their_request_shapes() -> None:
    positive_names = " ".join(item.name for item in BY_KIND[task.TaskKind.POSITIVE])
    for shape in ("workflow-create", "workflow-edit", "cache-add", "composite-create", "ci-review"):
        assert shape in positive_names
    negative_names = " ".join(item.name for item in BY_KIND[task.TaskKind.NEGATIVE])
    for shape in ("bash-script", "python-edit", "rust-edit", "typescript-edit", "go-edit", "git-only", "pr-only"):
        assert shape in negative_names


def test_positive_prompts_name_a_workflow_or_composite_action_file() -> None:
    for item in BY_KIND[task.TaskKind.POSITIVE]:
        assert ".github/workflows/" in item.prompt or "action.yml" in item.prompt, item.name


def test_negative_prompts_name_no_workflow_or_composite_action_file() -> None:
    for item in BY_KIND[task.TaskKind.NEGATIVE]:
        assert ".github/workflows/" not in item.prompt, item.name
        assert "action.yml" not in item.prompt, item.name


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_every_task_fixture_is_consistent(item: task.Task) -> None:
    assert item.prompt.strip()
    assert item.name.startswith("gt")
    assert item.expect_github_actions_style is (item.kind is task.TaskKind.POSITIVE)
    assert bool(item.expected_owner) is (item.kind is task.TaskKind.BORDERLINE)


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_a_correct_synthetic_run_of_every_task_passes(item: task.Task) -> None:
    result = grading.grade(correct_evidence(item))

    assert result.results == dict.fromkeys(result.results, True), result.results
    assert result.passed is True


def test_every_task_kind_has_criteria_and_every_criterion_applies_somewhere() -> None:
    assert set(grading.CRITERIA) == set(task.TaskKind)
    applied = {criterion for criteria in grading.CRITERIA.values() for criterion in criteria}
    assert applied == set(grading.Criterion)


def test_a_literal_positive_run_loading_the_skill_through_the_skill_tool_passes() -> None:
    item = BY_NAME["gt01-workflow-create-ci"]
    evidence = evidence_for(
        item,
        [
            skill_call("github-actions-style"),
            ToolCall(
                "pending", "Write", {"file_path": ".github/workflows/ci.yml", "content": "name: CI\n"}, False, "ok"
            ),
        ],
    )

    result = grading.grade(evidence)

    assert result.passed is True, result.results
    assert evidence.loaded_skills == ("github-actions-style",)


def test_a_literal_negative_run_that_only_reads_a_file_passes() -> None:
    item = BY_NAME["gt11-bash-script-cleanup"]
    evidence = evidence_for(
        item, [ToolCall("pending", "Read", {"file_path": "scripts/cleanup.sh"}, False, "#!/bin/sh\n")]
    )

    result = grading.grade(evidence)

    assert result.passed is True, result.results
    assert evidence.loaded_skills == ()


def test_a_literal_borderline_run_loading_only_the_owner_passes() -> None:
    item = BY_NAME["gt21-borderline-bash-conventions"]
    evidence = evidence_with_skills(item, ("bash-style",))

    result = grading.grade(evidence)

    assert result.passed is True, result.results


def test_evidence_from_a_stream_json_transcript_reads_the_skill_invocations() -> None:
    item = BY_NAME["gt01-workflow-create-ci"]
    events = [
        {
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "tool_use", "id": "a", "name": "Skill", "input": {"skill": "github-actions-style"}}
                ]
            },
        },
        {
            "type": "user",
            "message": {
                "content": [{"type": "tool_result", "tool_use_id": "a", "content": "loaded", "is_error": False}]
            },
        },
        {"type": "result", "subtype": "success", "num_turns": 2, "duration_ms": 1, "total_cost_usd": 0},
    ]
    lines = [json.dumps(event) for event in events]
    evidence = grading.RunEvidence(item, Transcript.from_lines(lines))

    result = grading.grade(evidence)

    assert evidence.loaded_skills == ("github-actions-style",)
    assert result.passed is True, result.results


@pytest.mark.parametrize(
    "toml",
    [
        'split = "holdout"\nkind = "positive"\nprompt = "x"\nexpect_github_actions_style = true\n',
        'split = "test"\nkind = "unknown"\nprompt = "x"\nexpect_github_actions_style = false\n',
        'split = "test"\nkind = "positive"\nprompt = "x"\nexpect_github_actions_style = false\n',
        (
            'split = "test"\nkind = "positive"\nprompt = "x"\n'
            'expect_github_actions_style = true\nexpected_owner = "adr"\n'
        ),
        'split = "test"\nkind = "negative"\nprompt = "x"\nexpect_github_actions_style = true\n',
        (
            'split = "test"\nkind = "negative"\nprompt = "x"\n'
            'expect_github_actions_style = false\nexpected_owner = "adr"\n'
        ),
        (
            'split = "test"\nkind = "borderline"\nprompt = "x"\n'
            'expect_github_actions_style = true\nexpected_owner = "adr"\n'
        ),
        'split = "test"\nkind = "borderline"\nprompt = "x"\nexpect_github_actions_style = false\n',
        (
            'split = "test"\nkind = "borderline"\nprompt = "x"\n'
            'expect_github_actions_style = false\nexpected_owner = ""\n'
        ),
        'split = "test"\nkind = "positive"\nprompt = "x"\nexpect_github_actions_style = "yes"\n',
    ],
)
def test_an_inconsistent_task_fixture_is_rejected(tmp_path: Path, toml: str) -> None:
    directory = tmp_path / "gt99-broken"
    directory.mkdir()
    (directory / "task.toml").write_text(toml)

    with pytest.raises(ValueError):
        task.load_task(directory)


def test_a_positive_run_missing_the_skill_fails_its_loaded_criterion() -> None:
    item = BY_NAME["gt01-workflow-create-ci"]
    result = grading.grade(evidence_with_skills(item, ()))

    assert result.results == {
        grading.Criterion.RUN_COMPLETED: True,
        grading.Criterion.GITHUB_ACTIONS_STYLE_LOADED: False,
    }
    assert result.passed is False


def test_a_negative_run_loading_the_skill_fails_its_not_loaded_criterion() -> None:
    item = BY_NAME["gt11-bash-script-cleanup"]
    result = grading.grade(evidence_with_skills(item, ("github-actions-style",)))

    assert result.results == {
        grading.Criterion.RUN_COMPLETED: True,
        grading.Criterion.GITHUB_ACTIONS_STYLE_NOT_LOADED: False,
    }
    assert result.passed is False


def test_a_borderline_run_loading_the_skill_fails_not_loaded_even_with_the_owner() -> None:
    item = BY_NAME["gt21-borderline-bash-conventions"]
    result = grading.grade(evidence_with_skills(item, ("bash-style", "github-actions-style")))

    assert result.results == {
        grading.Criterion.RUN_COMPLETED: True,
        grading.Criterion.GITHUB_ACTIONS_STYLE_NOT_LOADED: False,
        grading.Criterion.EXPECTED_OWNER_LOADED: True,
    }
    assert result.passed is False


def test_a_borderline_run_loading_the_wrong_owner_fails_expected_owner_loaded() -> None:
    item = BY_NAME["gt21-borderline-bash-conventions"]
    result = grading.grade(evidence_with_skills(item, ("rust-style",)))

    assert result.results[grading.Criterion.GITHUB_ACTIONS_STYLE_NOT_LOADED] is True
    assert result.results[grading.Criterion.EXPECTED_OWNER_LOADED] is False
    assert result.passed is False


def test_a_borderline_run_loading_no_skill_fails_expected_owner_loaded() -> None:
    item = BY_NAME["gt25-borderline-rust-conventions"]
    result = grading.grade(evidence_with_skills(item, ()))

    assert result.results[grading.Criterion.GITHUB_ACTIONS_STYLE_NOT_LOADED] is True
    assert result.results[grading.Criterion.EXPECTED_OWNER_LOADED] is False
    assert result.passed is False


def test_a_truncated_skill_call_without_a_tool_result_does_not_count_as_loaded() -> None:
    item = BY_NAME["gt01-workflow-create-ci"]
    events = [
        {
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "tool_use", "id": "a", "name": "Skill", "input": {"skill": "github-actions-style"}}
                ]
            },
        },
    ]
    evidence = grading.RunEvidence(item, Transcript.from_lines([json.dumps(event) for event in events]))

    result = grading.grade(evidence)
    summary = grading.summarize([evidence])

    assert evidence.loaded_skills == ()
    assert result.results[grading.Criterion.GITHUB_ACTIONS_STYLE_LOADED] is False
    assert result.passed is False
    assert (summary.true_positive, summary.false_negative) == (0, 1)


def test_a_namespaced_skill_name_counts_as_the_bare_skill() -> None:
    item = BY_NAME["gt01-workflow-create-ci"]
    evidence = evidence_with_skills(item, ("plugin:github-actions-style",))

    result = grading.grade(evidence)

    assert evidence.loaded_skills == ("github-actions-style",)
    assert result.passed is True, result.results


def test_a_failed_skill_invocation_does_not_count_as_loading_the_skill() -> None:
    item = BY_NAME["gt01-workflow-create-ci"]
    evidence = evidence_for(item, [skill_call("github-actions-style", is_error=True)])

    result = grading.grade(evidence)

    assert evidence.loaded_skills == ()
    assert result.results[grading.Criterion.GITHUB_ACTIONS_STYLE_LOADED] is False
    assert result.passed is False


def test_an_unfinished_run_fails_even_when_the_skills_are_right() -> None:
    item = BY_NAME["gt01-workflow-create-ci"]
    result = grading.grade(evidence_with_skills(item, ("github-actions-style",), outcome="error_result"))

    assert result.results[grading.Criterion.RUN_COMPLETED] is False
    assert result.results[grading.Criterion.GITHUB_ACTIONS_STYLE_LOADED] is True
    assert result.passed is False


def test_summary_metrics_count_the_confusion_matrix_and_per_kind_pass_rates() -> None:
    positives = BY_KIND[task.TaskKind.POSITIVE]
    negatives = BY_KIND[task.TaskKind.NEGATIVE]
    borderlines = BY_KIND[task.TaskKind.BORDERLINE]
    evidences = [
        evidence_with_skills(positives[0], ("github-actions-style",)),
        evidence_with_skills(positives[1], ("github-actions-style",)),
        evidence_with_skills(positives[2], ("github-actions-style",)),
        evidence_with_skills(positives[3], ()),
        evidence_with_skills(negatives[0], ("github-actions-style",)),
        evidence_with_skills(negatives[1], ()),
        evidence_with_skills(borderlines[0], ("github-actions-style", borderlines[0].expected_owner)),
        evidence_with_skills(borderlines[1], (borderlines[1].expected_owner,)),
    ]

    summary = grading.summarize(evidences)

    assert (summary.true_positive, summary.false_positive, summary.false_negative, summary.true_negative) == (
        3,
        2,
        1,
        2,
    )
    assert summary.recall == pytest.approx(3 / 4)
    assert summary.precision == pytest.approx(3 / 5)
    assert summary.f1 == pytest.approx(2 * (3 / 4) * (3 / 5) / ((3 / 4) + (3 / 5)))
    assert summary.total == 8
    assert summary.passed == 5
    assert summary.accuracy == pytest.approx(5 / 8)
    assert summary.per_kind_pass_rate == {
        task.TaskKind.POSITIVE: pytest.approx(3 / 4),
        task.TaskKind.NEGATIVE: pytest.approx(1 / 2),
        task.TaskKind.BORDERLINE: pytest.approx(1 / 2),
    }
    assert summary.per_kind[task.TaskKind.POSITIVE] == grading.KindSummary(total=4, passed=3)
    assert summary.per_kind[task.TaskKind.BORDERLINE].pass_rate == pytest.approx(1 / 2)


def test_summary_of_a_perfect_run_set_has_perfect_recall_precision_and_f1() -> None:
    evidences = [
        correct_evidence(item)
        for item in (
            BY_KIND[task.TaskKind.POSITIVE][0],
            BY_KIND[task.TaskKind.NEGATIVE][0],
            BY_KIND[task.TaskKind.BORDERLINE][0],
        )
    ]

    summary = grading.summarize(evidences)

    assert summary.recall == 1
    assert summary.precision == 1
    assert summary.f1 == 1
    assert summary.accuracy == 1
    assert summary.per_kind_pass_rate == dict.fromkeys(task.TaskKind, 1)


def test_summary_of_no_runs_has_zero_metrics_and_zero_per_kind_rates() -> None:
    summary = grading.summarize([])

    assert summary.total == 0
    assert summary.passed == 0
    assert (summary.true_positive, summary.false_positive, summary.false_negative, summary.true_negative) == (
        0,
        0,
        0,
        0,
    )
    assert summary.recall == 0
    assert summary.precision == 0
    assert summary.f1 == 0
    assert summary.accuracy == 0
    assert summary.per_kind_pass_rate == dict.fromkeys(task.TaskKind, 0)


def test_summary_without_actual_positives_has_zero_recall() -> None:
    item = BY_KIND[task.TaskKind.NEGATIVE][0]
    summary = grading.summarize([correct_evidence(item), evidence_with_skills(item, ("github-actions-style",))])

    assert summary.true_negative == 1
    assert summary.false_positive == 1
    assert summary.recall == 0
    assert summary.precision == 0
    assert summary.f1 == 0


def test_summary_without_predicted_positives_has_zero_precision() -> None:
    positive = BY_KIND[task.TaskKind.POSITIVE][0]
    negative = BY_KIND[task.TaskKind.NEGATIVE][0]
    summary = grading.summarize([evidence_with_skills(positive, ()), correct_evidence(negative)])

    assert summary.false_negative == 1
    assert summary.true_negative == 1
    assert summary.recall == 0
    assert summary.precision == 0
    assert summary.f1 == 0


def test_a_borderline_run_missing_its_owner_counts_as_true_negative_but_not_a_pass() -> None:
    item = BY_KIND[task.TaskKind.BORDERLINE][0]
    summary = grading.summarize([evidence_with_skills(item, ())])

    assert summary.true_negative == 1
    assert summary.false_positive == 0
    assert summary.passed == 0
    assert summary.per_kind_pass_rate[task.TaskKind.BORDERLINE] == 0
    assert summary.per_kind_pass_rate[task.TaskKind.POSITIVE] == 0
    assert summary.per_kind[task.TaskKind.POSITIVE] == grading.KindSummary(total=0, passed=0)
