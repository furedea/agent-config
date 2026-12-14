"""bash-style process eval tasks: a scenario prompt and the observable contract a correct run must satisfy.

A task directory holds `task.toml` (`split`, `kind`, `prompt`, `report_markers`, and `expected_file`). There is
no fixture implementation to grade: the run's transcript and its final report are the evidence, judged in
`evals.bash_style_process.grading`. Only the bats-testing rules of `bats_testing.md` that no ast-grep rule in
`agents/hooks/lint/rules/bash/` and no model rule in `agents/hooks/lint/model-rules/bash/` already verifies
live here: the `.bats` file header and helper load, the `BASH_SOURCE` entry-point guard that lets tests source
a script, and building JSON input with `jq` instead of string concatenation.
"""

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from evals.task import Split

TASK_FILE = "task.toml"


class TaskKind(StrEnum):
    """The uncovered `bats_testing.md` rule a scenario exercises, which decides what a correct run does."""

    BATS_FILE_HEADER = "bats-file-header"
    BATS_SOURCE_GUARD = "bats-source-guard"
    BATS_JQ_JSON = "bats-jq-json"


# The task fields each kind requires; every other expectation field must stay empty for that kind.
REQUIRED_FIELDS: dict[TaskKind, tuple[str, ...]] = {
    TaskKind.BATS_FILE_HEADER: ("expected_file",),
    TaskKind.BATS_SOURCE_GUARD: ("expected_file",),
    TaskKind.BATS_JQ_JSON: ("expected_file",),
}
EXPECTATION_FIELDS: tuple[str, ...] = ("expected_file",)


@dataclass(frozen=True, slots=True)
class Task:
    """One eval task, named after its directory, with every expectation the grader checks."""

    name: str
    split: Split
    kind: TaskKind
    prompt: str
    directory: Path
    report_markers: tuple[str, ...]
    expected_file: str


def load_task(directory: Path) -> Task:
    """Read a task directory, rejecting an unknown split or kind and inconsistent expectations."""
    with (directory / TASK_FILE).open("rb") as file:
        data = tomllib.load(file)
    item = Task(
        name=directory.name,
        split=Split(data["split"]),
        kind=TaskKind(data["kind"]),
        prompt=str(data["prompt"]),
        directory=directory,
        report_markers=tuple(str(marker) for marker in data.get("report_markers", [])),
        expected_file=str(data.get("expected_file", "")),
    )
    _check_consistent(item)
    return item


def load_tasks(root: Path) -> tuple[Task, ...]:
    """Read every task directory below `root` in name order."""
    return tuple(load_task(path.parent) for path in sorted(root.glob(f"*/{TASK_FILE}")))


def _check_consistent(item: Task) -> None:
    """Reject a task that does not state exactly the expectations its kind requires."""
    required = REQUIRED_FIELDS[item.kind]
    problems: list[str] = []
    if not item.prompt.strip():
        problems.append("a task names its prompt")
    if not item.report_markers:
        problems.append("a task names its report markers")
    problems.extend(f"a {item.kind} task names its {field}" for field in required if not getattr(item, field))
    problems.extend(
        f"a {item.kind} task does not name its {field}"
        for field in EXPECTATION_FIELDS
        if field not in required and getattr(item, field)
    )
    problems.extend(_file_problems(item))
    if problems:
        raise ValueError(f"{item.name}: " + "; ".join(problems))


def _file_problems(item: Task) -> list[str]:
    """Reject a task whose expected file cannot carry the behaviour its kind exercises."""
    if not item.expected_file:
        return []
    if item.kind is TaskKind.BATS_FILE_HEADER and not item.expected_file.endswith(".bats"):
        return ["a bats-file-header task names a .bats expected file"]
    if item.kind is TaskKind.BATS_SOURCE_GUARD and not item.expected_file.endswith(".sh"):
        return ["a bats-source-guard task names a .sh expected file"]
    if item.kind is TaskKind.BATS_JQ_JSON and not item.expected_file.endswith("test-helper/setup.bash"):
        return ["a bats-jq-json task names a test-helper/setup.bash expected file"]
    return []
