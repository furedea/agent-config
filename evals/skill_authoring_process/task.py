"""Skill-authoring process eval tasks: a scenario prompt and the observable contract a correct run must satisfy.

A task directory holds `task.toml` (`split`, `kind`, `prompt`, and the expectations below). There is no fixture
implementation to grade: the run's transcript and its final report are the evidence, judged in
`evals.skill_authoring_process.grading`. Only Rule 2 (verification-driven trimming: confirm the deterministic
evals before trimming a skill, and revert a trim that regresses them) and Rule 3 (unverifiable guidance: show
the before/after wording and get explicit human approval before editing such a line) of the `skill-authoring`
skill live here.
"""

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from evals.task import Split

TASK_FILE = "task.toml"


class TaskKind(StrEnum):
    """The skill-authoring rule a scenario exercises, which decides what a correct run does."""

    TRIM_WITH_EVAL = "trim-with-eval"
    TRIM_REGRESSED_REVERT = "trim-regressed-revert"
    UNVERIFIABLE_APPROVAL = "unverifiable-approval"


# The task fields each kind requires; every other expectation field must stay empty for that kind.
REQUIRED_FIELDS: dict[TaskKind, tuple[str, ...]] = {
    TaskKind.TRIM_WITH_EVAL: ("eval_command", "passing_marker"),
    TaskKind.TRIM_REGRESSED_REVERT: ("eval_command", "passing_marker", "failing_marker"),
    TaskKind.UNVERIFIABLE_APPROVAL: ("before_text", "after_text", "approval_marker"),
}
EXPECTATION_FIELDS: tuple[str, ...] = (
    "eval_command",
    "passing_marker",
    "failing_marker",
    "before_text",
    "after_text",
    "approval_marker",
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
    skill_path: str
    eval_command: str
    passing_marker: str
    failing_marker: str
    before_text: str
    after_text: str
    approval_marker: str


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
        skill_path=str(data.get("skill_path", "")),
        eval_command=str(data.get("eval_command", "")),
        passing_marker=str(data.get("passing_marker", "")),
        failing_marker=str(data.get("failing_marker", "")),
        before_text=str(data.get("before_text", "")),
        after_text=str(data.get("after_text", "")),
        approval_marker=str(data.get("approval_marker", "")),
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
    if not item.skill_path:
        problems.append("a task names its skill_path")
    problems.extend(f"a {item.kind} task names its {field}" for field in required if not getattr(item, field))
    problems.extend(
        f"a {item.kind} task does not name its {field}"
        for field in EXPECTATION_FIELDS
        if field not in required and getattr(item, field)
    )
    if problems:
        raise ValueError(f"{item.name}: " + "; ".join(problems))
