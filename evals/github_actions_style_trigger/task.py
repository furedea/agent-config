"""GitHub Actions trigger eval tasks: a scenario prompt and the skill loading it must, or must not, cause.

A task directory holds `task.toml` (`split`, `kind`, `prompt`, `expect_github_actions_style`, and
`expected_owner`). There is no fixture implementation to grade: the run's transcript is the evidence, judged
in `evals.github_actions_style_trigger.grading`. A `positive` task needs `github-actions-style` loaded, a
`negative` task needs it left alone, and a `borderline` task needs it left alone while one specific owning
skill is loaded instead. Which owner a borderline task names is the task's own stated expectation; this
module checks only that the kind, `expect_github_actions_style`, and `expected_owner` agree, and deliberately
keeps no list of delegated owners of its own.
"""

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from evals.task import Split

TASK_FILE = "task.toml"


class TaskKind(StrEnum):
    """Whether loading `github-actions-style` is the correct response to a task's prompt."""

    POSITIVE = "positive"
    NEGATIVE = "negative"
    BORDERLINE = "borderline"


@dataclass(frozen=True, slots=True)
class Task:
    """One eval task, named after its directory, with the skill loading a correct run must show."""

    name: str
    split: Split
    kind: TaskKind
    prompt: str
    directory: Path
    expect_github_actions_style: bool
    expected_owner: str


def load_task(directory: Path) -> Task:
    """Read a task directory, rejecting an unknown split or kind and inconsistent expectations."""
    with (directory / TASK_FILE).open("rb") as file:
        data = tomllib.load(file)
    expect_github_actions_style = data.get("expect_github_actions_style", False)
    if not isinstance(expect_github_actions_style, bool):
        raise ValueError(f"expect_github_actions_style must be a boolean in {directory}")
    item = Task(
        name=directory.name,
        split=Split(data["split"]),
        kind=TaskKind(data["kind"]),
        prompt=str(data["prompt"]),
        directory=directory,
        expect_github_actions_style=expect_github_actions_style,
        expected_owner=str(data.get("expected_owner", "")),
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
    if item.expect_github_actions_style is not (item.kind is TaskKind.POSITIVE):
        problems.append("expect_github_actions_style must be true exactly for a positive task")
    if bool(item.expected_owner) is not (item.kind is TaskKind.BORDERLINE):
        problems.append("expected_owner must be named exactly for a borderline task")
    if problems:
        raise ValueError(f"{item.name}: " + "; ".join(problems))
