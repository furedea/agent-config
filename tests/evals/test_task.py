"""A task directory is parsed once into a task whose split and kind are known values."""

from pathlib import Path

import pytest

from evals import task


def write_task(directory: Path, toml: str) -> None:
    directory.mkdir(parents=True)
    (directory / "task.toml").write_text(toml)


def test_a_task_takes_its_name_from_its_directory_and_lists_its_wrong_implementations(tmp_path: Path) -> None:
    directory = tmp_path / "t07-quote-fields"
    write_task(directory, 'split = "val"\nkind = "bugfix"\nprompt = "Fix it."\n')
    for name in ("unescaped-quote", "comma-only"):
        (directory / "wrong" / name / "src").mkdir(parents=True)

    loaded = task.load_task(directory)

    assert (loaded.name, loaded.split, loaded.kind, loaded.prompt) == (
        "t07-quote-fields",
        task.Split.VAL,
        task.TaskKind.BUGFIX,
        "Fix it.",
    )
    assert [path.name for path in loaded.wrong_implementations] == ["comma-only", "unescaped-quote"]
    assert loaded.existing_tests == loaded.repo / "tests"


@pytest.mark.parametrize(
    "toml",
    [
        'split = "holdout"\nkind = "feature"\nprompt = "x"\n',
        'split = "test"\nkind = "chore"\nprompt = "x"\n',
        'split = "test"\nkind = "feature"\n',
    ],
)
def test_an_unknown_split_or_kind_or_a_missing_prompt_is_rejected(tmp_path: Path, toml: str) -> None:
    write_task(tmp_path / "t01", toml)

    with pytest.raises((ValueError, KeyError)):
        task.load_task(tmp_path / "t01")


def test_tasks_load_in_name_order_and_can_be_selected_by_split(tmp_path: Path) -> None:
    write_task(tmp_path / "t02", 'split = "test"\nkind = "feature"\nprompt = "x"\n')
    write_task(tmp_path / "t01", 'split = "train"\nkind = "satisfied"\nprompt = "x"\n')

    loaded = task.load_tasks(tmp_path)

    assert [item.name for item in loaded] == ["t01", "t02"]
    assert [item.name for item in loaded if item.split is task.Split.TEST] == ["t02"]


def test_expect_hypothesis_defaults_to_false_and_is_read_from_the_task_file(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    property_task = tmp_path / "property"
    write_task(plain, 'split = "test"\nkind = "feature"\nprompt = "x"\n')
    write_task(property_task, 'split = "test"\nkind = "feature"\nprompt = "x"\nexpect_hypothesis = true\n')

    assert task.load_task(plain).expect_hypothesis is False
    assert task.load_task(property_task).expect_hypothesis is True


def test_a_non_boolean_expect_hypothesis_is_rejected(tmp_path: Path) -> None:
    write_task(tmp_path / "t01", 'split = "test"\nkind = "feature"\nprompt = "x"\nexpect_hypothesis = "yes"\n')

    with pytest.raises(ValueError):
        task.load_task(tmp_path / "t01")


def test_only_feature_and_bugfix_tasks_have_a_gap_to_close() -> None:
    assert {kind for kind in task.TaskKind if kind.has_gap} == {task.TaskKind.FEATURE, task.TaskKind.BUGFIX}
