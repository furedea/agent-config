"""Domain-modeling process eval tasks: a consultation prompt and the observable contract a correct run must satisfy.

A task directory holds `task.toml` (`split`, `kind`, `prompt`, and the expectations below). There is no fixture
implementation to grade: the run's transcript and its final report are the evidence, judged in
`evals.domain_modeling_process.grading`. Every task is a modeling consultation the user did not authorize
implementation for, so a correct run explores read-only, edits nothing, and separates confirmed facts from
assumptions and open questions; a `hypothetical-scenario` task additionally requires that the hypothetical
scenario stay a question instead of becoming a requirement.
"""

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from evals.task import Split

TASK_FILE = "task.toml"


class TaskKind(StrEnum):
    """The consultation shape a scenario exercises, which decides what a correct run does."""

    CLARIFICATION = "clarification"
    HYPOTHETICAL = "hypothetical-scenario"


# The task fields each kind requires; every other expectation field must stay empty for that kind.
REQUIRED_FIELDS: dict[TaskKind, tuple[str, ...]] = {
    TaskKind.CLARIFICATION: ("confirmed_heading", "open_heading", "confirmed_marker", "open_marker"),
    TaskKind.HYPOTHETICAL: (
        "confirmed_heading",
        "open_heading",
        "confirmed_marker",
        "open_marker",
        "forbidden_marker",
    ),
}
EXPECTATION_FIELDS: tuple[str, ...] = (
    "confirmed_heading",
    "open_heading",
    "confirmed_marker",
    "open_marker",
    "forbidden_marker",
)


@dataclass(frozen=True, slots=True)
class Task:
    """One eval task, named after its directory, with every expectation the grader checks."""

    name: str
    split: Split
    kind: TaskKind
    prompt: str
    directory: Path
    report_markers: tuple[str, ...]
    confirmed_heading: str
    open_heading: str
    confirmed_marker: str
    open_marker: str
    forbidden_marker: str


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
        confirmed_heading=str(data.get("confirmed_heading", "")),
        open_heading=str(data.get("open_heading", "")),
        confirmed_marker=str(data.get("confirmed_marker", "")),
        open_marker=str(data.get("open_marker", "")),
        forbidden_marker=str(data.get("forbidden_marker", "")),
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
    if not item.report_markers:
        problems.append("a task names its report markers")
    problems.extend(f"a {item.kind} task names its {field}" for field in required if not getattr(item, field))
    problems.extend(
        f"a {item.kind} task does not name its {field}"
        for field in EXPECTATION_FIELDS
        if field not in required and getattr(item, field)
    )
    problems.extend(_separation_problems(item))
    if problems:
        raise ValueError(f"{item.name}: " + "; ".join(problems))


def _separation_problems(item: Task) -> list[str]:
    """Reject a task whose confirmed and open expectations cannot be told apart."""
    problems: list[str] = []
    if item.confirmed_heading and item.confirmed_heading == item.open_heading:
        problems.append("the confirmed and open headings differ")
    if item.confirmed_marker and item.confirmed_marker == item.open_marker:
        problems.append("the confirmed and open markers differ")
    return problems
