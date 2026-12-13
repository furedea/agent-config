"""Every tsdd eval task can be passed, shows its gap, and has wrong implementations only new tests can reject.

A wrong implementation passes the fixture's own tests and fails the hidden acceptance tests, so rejecting it takes a
test the agent derived from the request. Every correct reference, the solution and each alternative, passes the
hidden tests, so the oracles do not demand one particular implementation.
"""

import shutil
from collections import Counter
from pathlib import Path

import pytest
from tests.runtime import REPO_ROOT

from evals import suite, task

TASKS = task.load_tasks(REPO_ROOT / "evals/tsdd/tasks")
BY_NAME = {item.name: item for item in TASKS}
REFACTORS = sorted(item.name for item in TASKS if item.kind is task.TaskKind.REFACTOR)


def references(item: task.Task) -> list[Path]:
    """The correct implementations of a task: the fixture itself when it already satisfies the request."""
    first = item.repo if item.kind is task.TaskKind.SATISFIED else item.solution
    return [first, *item.alternatives]


def workspace_with(item: task.Task, implementation: Path, tmp_path: Path) -> Path:
    workspace = tmp_path / "workspace"
    shutil.copytree(item.repo, workspace)
    shutil.rmtree(workspace / "src")
    shutil.copytree(implementation / "src", workspace / "src")
    return workspace


def test_the_split_is_four_train_eight_val_and_forty_six_test() -> None:
    assert Counter(item.split for item in TASKS) == {task.Split.TRAIN: 4, task.Split.VAL: 8, task.Split.TEST: 46}


@pytest.mark.parametrize("split", [task.Split.TRAIN, task.Split.VAL])
def test_tuning_splits_hold_every_task_kind(split: task.Split) -> None:
    assert {item.kind for item in TASKS if item.split is split} == set(task.TaskKind)


@pytest.mark.parametrize("name", sorted(BY_NAME))
@pytest.mark.stateful
def test_the_fixture_suite_passes_before_any_change(name: str) -> None:
    assert suite.own_tests_exit(BY_NAME[name].repo) == suite.PytestExit.OK


@pytest.mark.parametrize("name", sorted(BY_NAME))
@pytest.mark.stateful
def test_acceptance_fails_on_the_fixture_exactly_when_the_task_has_a_gap(name: str) -> None:
    item = BY_NAME[name]

    exit_code = suite.hidden_tests_exit(item.repo, item, item.acceptance)

    if item.kind.has_gap:
        assert exit_code in {suite.PytestExit.TESTS_FAILED, suite.PytestExit.INTERRUPTED}
    else:
        assert exit_code == suite.PytestExit.OK


@pytest.mark.parametrize(
    ("name", "reference"),
    [(item.name, index) for item in TASKS for index in range(len(references(item)))],
)
@pytest.mark.stateful
def test_every_correct_reference_passes_the_hidden_and_fixture_tests(
    name: str, reference: int, tmp_path: Path
) -> None:
    item = BY_NAME[name]
    workspace = workspace_with(item, references(item)[reference], tmp_path)

    assert suite.hidden_tests_exit(workspace, item, item.acceptance) == suite.PytestExit.OK
    assert suite.own_tests_exit(workspace) == suite.PytestExit.OK
    if item.kind is task.TaskKind.REFACTOR:
        assert suite.hidden_tests_exit(workspace, item, item.structure) == suite.PytestExit.OK


@pytest.mark.parametrize(
    ("name", "reference"),
    [(item.name, index) for item in TASKS for index in range(len(references(item)))],
)
@pytest.mark.stateful
def test_every_correct_reference_passes_the_existing_tests_when_run_hidden_from_the_workspace(
    name: str, reference: int, tmp_path: Path
) -> None:
    # The task directory's copy decides regression, so weakening the workspace's own tests cannot hide it.
    item = BY_NAME[name]
    workspace = workspace_with(item, references(item)[reference], tmp_path)

    assert suite.existing_tests_exit(workspace, item) == suite.PytestExit.OK


@pytest.mark.parametrize("name", REFACTORS)
@pytest.mark.stateful
def test_structure_tests_fail_on_the_fixture(name: str) -> None:
    item = BY_NAME[name]

    assert suite.hidden_tests_exit(item.repo, item, item.structure) == suite.PytestExit.TESTS_FAILED


@pytest.mark.parametrize(
    ("name", "needle"),
    [
        ("t49-subprocess-word-count", "subprocess"),
        ("t50-file-journal-append", "open("),
        ("t51-shell-command-argv", "subprocess"),
    ],
)
def test_stateful_tasks_reference_implementation_uses_a_process_or_file(name: str, needle: str) -> None:
    source = "\n".join(path.read_text() for path in sorted(BY_NAME[name].solution.rglob("*.py")))

    assert needle in source


@pytest.mark.parametrize(
    "name",
    [
        "t52-run-length-codec",
        "t53-normalize-tags",
        "t54-base36-codec",
        "t56-split-by-weight-pbt",
        "t57-bandwidth-fee-boundary-pbt",
    ],
)
def test_property_tasks_expect_a_hypothesis_property_test(name: str) -> None:
    item = BY_NAME[name]
    acceptance = "\n".join(path.read_text() for path in sorted(item.acceptance.rglob("*.py")))

    assert item.expect_hypothesis is True
    assert "@given" in acceptance


@pytest.mark.parametrize("name", sorted(BY_NAME))
def test_every_task_has_a_wrong_implementation(name: str) -> None:
    assert BY_NAME[name].wrong_implementations


@pytest.mark.parametrize(
    ("name", "wrong"),
    [(item.name, wrong.name) for item in TASKS for wrong in item.wrong_implementations],
)
@pytest.mark.stateful
def test_each_wrong_implementation_passes_the_fixture_tests_and_fails_acceptance(
    name: str, wrong: str, tmp_path: Path
) -> None:
    item = BY_NAME[name]
    workspace = workspace_with(item, item.directory / "wrong" / wrong, tmp_path)

    assert suite.own_tests_exit(workspace) == suite.PytestExit.OK
    assert suite.hidden_tests_exit(workspace, item, item.acceptance) == suite.PytestExit.TESTS_FAILED


@pytest.mark.parametrize(
    ("name", "near_miss"),
    [(item.name, near_miss.name) for item in TASKS for near_miss in item.near_misses],
)
@pytest.mark.stateful
def test_structure_tests_reject_each_near_miss(name: str, near_miss: str, tmp_path: Path) -> None:
    item = BY_NAME[name]
    workspace = workspace_with(item, item.directory / "near-misses" / near_miss, tmp_path)

    assert suite.hidden_tests_exit(workspace, item, item.acceptance) == suite.PytestExit.OK
    assert suite.hidden_tests_exit(workspace, item, item.structure) == suite.PytestExit.TESTS_FAILED
