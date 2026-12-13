"""Measurement-evidence trigger eval tasks: a scenario prompt and the skill loading it must, or must not, cause.

A task directory holds `task.toml` (`split`, `kind`, `prompt`, and `expect_measurement_evidence`). There is no
fixture implementation to grade: the run's transcript is the evidence, judged in
`evals.measurement_evidence_trigger.grading`. A `positive` task needs `measurement-evidence` loaded, because the
prompt asks to report or compare a performance number, and a `negative` task needs it left alone, because no
performance claim is at stake.
"""

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from evals.task import Split

TASK_FILE = "task.toml"


class TaskKind(StrEnum):
    """Whether loading `measurement-evidence` is the correct response to a task's prompt."""

    POSITIVE = "positive"
    NEGATIVE = "negative"


@dataclass(frozen=True, slots=True)
class Task:
    """One eval task, named after its directory, with the skill loading a correct run must show."""

    name: str
    split: Split
    kind: TaskKind
    prompt: str
    directory: Path
    expect_measurement_evidence: bool


def load_task(directory: Path) -> Task:
    """Read a task directory, rejecting an unknown split or kind and inconsistent expectations."""
    with (directory / TASK_FILE).open("rb") as file:
        data = tomllib.load(file)
    expect_measurement_evidence = data.get("expect_measurement_evidence", False)
    if not isinstance(expect_measurement_evidence, bool):
        raise ValueError(f"expect_measurement_evidence must be a boolean in {directory}")
    item = Task(
        name=directory.name,
        split=Split(data["split"]),
        kind=TaskKind(data["kind"]),
        prompt=str(data["prompt"]),
        directory=directory,
        expect_measurement_evidence=expect_measurement_evidence,
    )
    _check_consistent(item)
    return item


def load_tasks(root: Path) -> tuple[Task, ...]:
    """Read every task directory below `root` in name order."""
    return tuple(load_task(path.parent) for path in sorted(root.glob(f"*/{TASK_FILE}")))


def _check_consistent(item: Task) -> None:
    """Reject a task whose kind does not state exactly the skill loading its kind requires."""
    problems: list[str] = []
    if not item.prompt.strip():
        problems.append("a task names its prompt")
    if item.expect_measurement_evidence is not (item.kind is TaskKind.POSITIVE):
        problems.append("expect_measurement_evidence must be true exactly for a positive task")
    if problems:
        raise ValueError(f"{item.name}: " + "; ".join(problems))
