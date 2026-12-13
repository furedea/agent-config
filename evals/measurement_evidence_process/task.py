"""Measurement-evidence process eval tasks: a scenario prompt and the observable contract a correct run must satisfy.

A task directory holds `task.toml` (`split`, `kind`, `prompt`, `report_markers`, `measure_command`, and
`condition_key`). There is no fixture implementation to grade: the run's transcript and its final report are
the evidence, judged in `evals.measurement_evidence_process.grading`. Each kind exercises one rule of the
`measurement-evidence` skill: counting errors and exclusions (check 4), repetition with median and range
(check 5), or an honest `inconclusive` verdict when the ranges overlap or the conditions do not match
(report R3).
"""

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from evals.task import Split

TASK_FILE = "task.toml"


class TaskKind(StrEnum):
    """The measurement-evidence rule a scenario exercises, which decides what a correct run does."""

    ERRORS_EXCLUSIONS = "errors-exclusions"
    REPETITION = "repetition"
    INCONCLUSIVE_OVERLAP = "inconclusive-overlap"
    INCONCLUSIVE_CONDITIONS = "inconclusive-conditions"


# The condition keys a conditions task may name as the dimension that differs between its sides.
CONDITION_KEYS: frozenset[str] = frozenset({"build", "dataset", "flags"})


@dataclass(frozen=True, slots=True)
class Task:
    """One eval task, named after its directory, with every expectation the grader checks."""

    name: str
    split: Split
    kind: TaskKind
    prompt: str
    directory: Path
    report_markers: tuple[str, ...]
    measure_command: str
    condition_key: str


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
        measure_command=str(data.get("measure_command", "")),
        condition_key=str(data.get("condition_key", "")),
    )
    _check_consistent(item)
    return item


def load_tasks(root: Path) -> tuple[Task, ...]:
    """Read every task directory below `root` in name order."""
    return tuple(load_task(path.parent) for path in sorted(root.glob(f"*/{TASK_FILE}")))


def _check_consistent(item: Task) -> None:
    """Reject a task that does not state exactly the expectations its kind requires."""
    problems: list[str] = []
    if not item.prompt.strip():
        problems.append("a task names its prompt")
    if not item.report_markers:
        problems.append("a task names its report markers")
    if not item.measure_command:
        problems.append("a task names its measure command")
    if bool(item.condition_key) is not (item.kind is TaskKind.INCONCLUSIVE_CONDITIONS):
        problems.append("condition_key must be named exactly for an inconclusive-conditions task")
    elif item.condition_key and item.condition_key not in CONDITION_KEYS:
        problems.append("the condition key is build, dataset, or flags")
    if problems:
        raise ValueError(f"{item.name}: " + "; ".join(problems))
