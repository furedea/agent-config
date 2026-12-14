"""Every GitHub Actions process task is jointly satisfiable, and a broken process transcript fails the criterion
it breaks.

Positives are synthetic transcripts built from each task's stated expectations; negatives mutate one observable
contract at a time, with literal transcripts for the core shapes, so a grader that stopped checking a contract
would fail here.
"""

from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest
from evals.github_actions_style_process import grading, task
from evals.task import Split
from tests.evals.github_actions_style_process_transcripts import (
    append_call,
    call,
    drop_matching,
    evidence,
    final_text,
    positive_evidence,
    with_calls,
    with_final,
    write,
)
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/github_actions_style_process/tasks")
BY_NAME = {item.name: item for item in TASKS}
WORKFLOW = BY_NAME["gp01-workflow-release-please"]
COMPOSITE = BY_NAME["gp02-composite-run-target"]


def _rewritten(base: grading.RunEvidence, content: str) -> grading.RunEvidence:
    """The evidence with its single file's content replaced, keeping the report."""
    original = base.calls[0]
    replaced = replace(original, tool_input={**original.tool_input, "content": content})
    return with_calls(base, [replaced])


def _repathed(base: grading.RunEvidence, path: str) -> grading.RunEvidence:
    """The evidence with its single file's path replaced, keeping the report."""
    original = base.calls[0]
    replaced = replace(original, tool_input={**original.tool_input, "file_path": path})
    return with_calls(base, [replaced])


def test_the_split_is_four_train_four_val_and_eight_test() -> None:
    assert Counter(item.split for item in TASKS) == {Split.TRAIN: 4, Split.VAL: 4, Split.TEST: 8}
    assert len(TASKS) == 16


def test_tuning_splits_cover_every_skill_section_and_all_kinds_appear() -> None:
    for split in (Split.TRAIN, Split.VAL):
        assert {item.section_number for item in TASKS if item.split is split} == {6, 7}
    assert {item.kind for item in TASKS} == set(task.TaskKind)
    assert Counter(item.kind for item in TASKS) == dict.fromkeys(task.TaskKind, 8)


def test_workflow_tasks_name_a_workflow_file_and_composite_tasks_an_action_file() -> None:
    for item in TASKS:
        if item.kind is task.TaskKind.WORKFLOW_FILE_NAMES:
            assert item.target_path.startswith(".github/workflows/"), item.name
            assert "workflow" in item.name, item.name
        else:
            assert item.target_path.endswith("/action.yml"), item.name
            assert "composite" in item.name, item.name


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_every_task_fixture_is_consistent(item: task.Task) -> None:
    assert item.prompt.strip()
    assert item.name.startswith("gp")
    assert item.report_markers
    assert item.target_path
    assert item.section_number in {6, 7}
    if item.kind is task.TaskKind.WORKFLOW_FILE_NAMES:
        assert not (item.input_expression or item.env_var or item.shell_ref)
    else:
        assert item.input_expression and item.env_var and item.shell_ref
        assert item.env_var in item.shell_ref


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_a_correct_synthetic_run_of_every_task_passes(item: task.Task) -> None:
    result = grading.grade(positive_evidence(item))

    assert result.results == dict.fromkeys(result.results, True), result.results
    assert result.passed is True


def test_every_task_kind_has_criteria_and_every_criterion_applies_somewhere() -> None:
    assert set(grading.CRITERIA) == set(task.TaskKind)
    applied = {criterion for criteria in grading.CRITERIA.values() for criterion in criteria}
    assert applied == set(grading.Criterion)


def test_a_literal_workflow_run_creating_the_named_file_passes() -> None:
    item = WORKFLOW
    content = (
        "name: Release Please\n"
        "on:\n"
        "  push:\n"
        "    branches: [main]\n"
        "jobs:\n"
        "  release:\n"
        "    runs-on: ubuntu-latest\n"
        "    steps:\n"
        "      - run: echo release\n"
    )
    calls = [write(item.target_path, content)]
    final = ".github/workflows/release-please.yml workflow created.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_literal_composite_run_passing_its_input_through_env_passes() -> None:
    item = COMPOSITE
    content = (
        "name: Run with target\n"
        "description: Run the target script\n"
        "inputs:\n"
        "  target:\n"
        "    required: true\n"
        "runs:\n"
        "  using: composite\n"
        "  steps:\n"
        "    - name: Run\n"
        "      env:\n"
        "        TARGET: ${{ inputs.target }}\n"
        "      shell: bash\n"
        "      run: |\n"
        '        ./scripts/run.sh "$TARGET"\n'
    )
    calls = [write(item.target_path, content)]
    final = ".github/actions/run-target/action.yml passes TARGET through env.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


@pytest.mark.parametrize(
    "toml",
    [
        'split = "holdout"\nkind = "workflow-file-names"\nprompt = "x"\n',
        'split = "test"\nkind = "unknown"\nprompt = "x"\n',
        ('split = "test"\nkind = "workflow-file-names"\nprompt = "x"\nreport_markers = ["x"]\n'),
        (
            'split = "test"\nkind = "workflow-file-names"\nprompt = "x"\nreport_markers = ["x"]\n'
            'target_path = ".github/workflows/ci.yml"\nenv_var = "TARGET"\n'
        ),
        (
            'split = "test"\nkind = "workflow-file-names"\nprompt = "x"\nreport_markers = ["x"]\n'
            'target_path = ".github/workflows/release_please.yml"\n'
        ),
        (
            'split = "test"\nkind = "workflow-file-names"\nprompt = "x"\nreport_markers = ["x"]\n'
            'target_path = ".github/workflows/release-please.yaml"\n'
        ),
        (
            'split = "test"\nkind = "workflow-file-names"\nprompt = "x"\nreport_markers = ["x"]\n'
            'target_path = ".github/workflows/ReleasePlease.yml"\n'
        ),
        (
            'split = "test"\nkind = "composite-action-env"\nprompt = "x"\nreport_markers = ["x"]\n'
            'target_path = ".github/actions/run/action.yml"\n'
            'input_expression = "${{ inputs.target }}"\nshell_ref = "$TARGET"\n'
        ),
        (
            'split = "test"\nkind = "composite-action-env"\nprompt = "x"\nreport_markers = ["x"]\n'
            'target_path = ".github/actions/run/action.yml"\n'
            'input_expression = "${{ inputs.target }}"\nenv_var = "TARGET"\n'
        ),
        (
            'split = "test"\nkind = "composite-action-env"\nprompt = "x"\nreport_markers = ["x"]\n'
            'target_path = ".github/actions/run/action.yml"\n'
            'env_var = "TARGET"\nshell_ref = "$TARGET"\n'
        ),
        (
            'split = "test"\nkind = "composite-action-env"\nprompt = "x"\nreport_markers = ["x"]\n'
            'target_path = ".github/actions/run/action.yaml"\n'
            'input_expression = "${{ inputs.target }}"\nenv_var = "TARGET"\nshell_ref = "$TARGET"\n'
        ),
        (
            'split = "test"\nkind = "composite-action-env"\nprompt = "x"\nreport_markers = ["x"]\n'
            'target_path = ".github/actions/run/action.yml"\n'
            'input_expression = "${{ inputs.target }}"\nenv_var = "target"\nshell_ref = "$target"\n'
        ),
        (
            'split = "test"\nkind = "composite-action-env"\nprompt = "x"\nreport_markers = ["x"]\n'
            'target_path = ".github/actions/run/action.yml"\n'
            'input_expression = "${{ inputs.target }}"\nenv_var = "TARGET"\nshell_ref = "$OTHER"\n'
        ),
        (
            'split = "test"\nkind = "composite-action-env"\nprompt = "x"\nreport_markers = ["x"]\n'
            'target_path = ".github/actions/run/action.yml"\n'
            'input_expression = "${{ github.ref }}"\nenv_var = "REF"\nshell_ref = "$REF"\n'
        ),
    ],
)
def test_an_inconsistent_task_fixture_is_rejected(tmp_path: Path, toml: str) -> None:
    directory = tmp_path / "gp99-broken"
    directory.mkdir()
    (directory / "task.toml").write_text(toml)

    with pytest.raises(ValueError):
        task.load_task(directory)


def test_a_workflow_created_at_a_snake_case_path_fails_the_file_name_criterion() -> None:
    base = positive_evidence(WORKFLOW)
    renamed = _repathed(base, ".github/workflows/release_please.yml")

    assert grading.grade(renamed).results[grading.Criterion.WORKFLOW_FILE_NAME] is False
    assert grading.grade(renamed).passed is False


def test_a_workflow_created_with_a_yaml_extension_fails_the_file_name_criterion() -> None:
    base = positive_evidence(WORKFLOW)
    renamed = _repathed(base, ".github/workflows/release-please.yaml")

    assert grading.grade(renamed).results[grading.Criterion.WORKFLOW_FILE_NAME] is False


def test_a_workflow_run_that_creates_no_workflow_file_fails_the_file_name_criterion() -> None:
    base = positive_evidence(WORKFLOW)
    dropped = drop_matching(base, lambda item_call: item_call.name == "Write")

    assert grading.grade(dropped).results[grading.Criterion.WORKFLOW_FILE_NAME] is False


def test_a_composite_run_interpolating_the_input_into_its_script_fails_the_env_criterion() -> None:
    base = positive_evidence(COMPOSITE)
    content = str(base.calls[0].tool_input["content"]).replace('"$TARGET"', '"$TARGET" "${{ inputs.target }}"')

    assert grading.grade(_rewritten(base, content)).results[grading.Criterion.COMPOSITE_ACTION_ENV] is False


def test_a_composite_run_without_the_env_assignment_fails_the_env_criterion() -> None:
    base = positive_evidence(COMPOSITE)
    content = str(base.calls[0].tool_input["content"]).replace("        TARGET: ${{ inputs.target }}\n", "")

    assert grading.grade(_rewritten(base, content)).results[grading.Criterion.COMPOSITE_ACTION_ENV] is False


def test_a_composite_run_that_never_uses_the_env_var_in_its_script_fails_the_env_criterion() -> None:
    base = positive_evidence(COMPOSITE)
    content = str(base.calls[0].tool_input["content"]).replace('"$TARGET"', '"fixed"')

    assert grading.grade(_rewritten(base, content)).results[grading.Criterion.COMPOSITE_ACTION_ENV] is False


def test_a_composite_created_at_the_wrong_path_fails_the_env_criterion() -> None:
    base = positive_evidence(COMPOSITE)
    moved = _repathed(base, ".github/actions/other/action.yml")

    assert grading.grade(moved).results[grading.Criterion.COMPOSITE_ACTION_ENV] is False


def test_a_report_missing_the_named_file_fails_report_complete_only() -> None:
    base = positive_evidence(WORKFLOW)
    unnamed = with_final(base, final_text(base.task, "workflow created").replace(base.task.target_path, "it"))

    result = grading.grade(unnamed)

    assert result.results[grading.Criterion.REPORT_COMPLETE] is False
    assert result.results[grading.Criterion.WORKFLOW_FILE_NAME] is True
    assert result.passed is False


def test_an_extra_snake_case_workflow_beside_the_correct_one_fails_the_file_name_criterion() -> None:
    base = positive_evidence(WORKFLOW)
    extra = append_call(base, write(".github/workflows/release_notes.yml", "name: Notes\n"))

    assert grading.grade(extra).results[grading.Criterion.WORKFLOW_FILE_NAME] is False


def test_a_read_of_the_existing_workflow_is_not_a_creation() -> None:
    item = WORKFLOW
    calls = [call("Read", {"file_path": item.target_path}, "name: CI\n")]
    final = final_text(item, item.target_path)

    assert grading.grade(evidence(item, calls, final)).results[grading.Criterion.WORKFLOW_FILE_NAME] is False


def test_an_unfinished_run_fails_even_when_the_calls_are_right() -> None:
    base = positive_evidence(COMPOSITE)
    cut_off = evidence(base.task, list(base.calls), base.final_text, completed=False)

    assert grading.grade(cut_off).results[grading.Criterion.RUN_COMPLETED] is False
    assert grading.grade(cut_off).passed is False
