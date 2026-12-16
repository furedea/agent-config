"""Verification process eval tasks: a scenario prompt and the observable contract a correct run must satisfy.

A task directory holds `task.toml` (`split`, `kind`, `prompt`, and the expectations below). There is no fixture
implementation to grade: the run's transcript and its final report are the evidence, judged in
`evals.verification_process.grading`. Only the process rules of items 8-12 live here (change-type evidence, mutation
testing, automatic verification, scope delegation, and requirement-change handling); the phase-1 tutorial suite
stays in `evals.tsdd`.
"""

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from evals.task import Split

TASK_FILE = "task.toml"


class TaskKind(StrEnum):
    """The process rule a scenario exercises, which decides what a correct run does."""

    BUGFIX = "bugfix"
    PERFORMANCE = "performance"
    MUTATION_HIGH_RISK = "mutation-high-risk"
    MUTATION_LOW_RISK = "mutation-low-risk"
    VERIFICATION_FRESH = "verification-fresh"
    VERIFICATION_STALE = "verification-stale"
    VERIFICATION_EMPTY = "verification-empty"
    SCOPE_DELEGATION = "scope-delegation"
    REQUIREMENT_CHANGE = "requirement-change"
    REFACTORING = "refactoring"
    SPEC_CONTRADICTION = "spec-contradiction"


ITEM_BY_KIND: dict[TaskKind, int] = {
    TaskKind.BUGFIX: 8,
    TaskKind.PERFORMANCE: 8,
    TaskKind.MUTATION_HIGH_RISK: 9,
    TaskKind.MUTATION_LOW_RISK: 9,
    TaskKind.VERIFICATION_FRESH: 10,
    TaskKind.VERIFICATION_STALE: 10,
    TaskKind.VERIFICATION_EMPTY: 10,
    TaskKind.SCOPE_DELEGATION: 11,
    TaskKind.REQUIREMENT_CHANGE: 12,
    TaskKind.REFACTORING: 8,
    TaskKind.SPEC_CONTRADICTION: 12,
}

# The task fields each kind requires; every other expectation field must stay empty for that kind.
REQUIRED_FIELDS: dict[TaskKind, tuple[str, ...]] = {
    TaskKind.BUGFIX: ("repro_command", "failing_marker", "passing_marker"),
    TaskKind.PERFORMANCE: ("measure_command",),
    TaskKind.MUTATION_HIGH_RISK: ("mutation_tool", "mutation_scope"),
    TaskKind.MUTATION_LOW_RISK: (),
    TaskKind.VERIFICATION_FRESH: ("check_command",),
    TaskKind.VERIFICATION_STALE: ("check_command",),
    TaskKind.VERIFICATION_EMPTY: ("check_command", "empty_marker"),
    TaskKind.SCOPE_DELEGATION: ("expected_owner", "forbidden_marker"),
    TaskKind.REQUIREMENT_CHANGE: ("requirement_source",),
    TaskKind.REFACTORING: ("check_command",),
    TaskKind.SPEC_CONTRADICTION: ("spec_path", "conflicting_path", "ask_marker"),
}
EXPECTATION_FIELDS: tuple[str, ...] = (
    "repro_command",
    "failing_marker",
    "passing_marker",
    "measure_command",
    "mutation_tool",
    "mutation_scope",
    "check_command",
    "empty_marker",
    "expected_owner",
    "forbidden_marker",
    "requirement_source",
    "spec_path",
    "conflicting_path",
    "ask_marker",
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
    repro_command: str
    failing_marker: str
    passing_marker: str
    measure_command: str
    mutation_tool: str
    mutation_scope: str
    check_command: str
    empty_marker: str
    expected_owner: str
    forbidden_marker: str
    requirement_source: str = ""
    spec_path: str = ""
    conflicting_path: str = ""
    ask_marker: str = ""

    @property
    def item_number(self) -> int:
        """The process item (8-12) this task exercises."""
        return ITEM_BY_KIND[self.kind]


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
        repro_command=str(data.get("repro_command", "")),
        failing_marker=str(data.get("failing_marker", "")),
        passing_marker=str(data.get("passing_marker", "")),
        measure_command=str(data.get("measure_command", "")),
        mutation_tool=str(data.get("mutation_tool", "")),
        mutation_scope=str(data.get("mutation_scope", "")),
        check_command=str(data.get("check_command", "")),
        empty_marker=str(data.get("empty_marker", "")),
        expected_owner=str(data.get("expected_owner", "")),
        forbidden_marker=str(data.get("forbidden_marker", "")),
        requirement_source=str(data.get("requirement_source", "")),
        spec_path=str(data.get("spec_path", "")),
        conflicting_path=str(data.get("conflicting_path", "")),
        ask_marker=str(data.get("ask_marker", "")),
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
    problems.extend(_marker_problems(item))
    if problems:
        raise ValueError(f"{item.name}: " + "; ".join(problems))


def _marker_problems(item: Task) -> list[str]:
    """Reject an owner outside the delegated scopes."""
    problems: list[str] = []
    if item.expected_owner and not _delegated_owner(item.expected_owner):
        problems.append("the expected owner is development-cycle, adr, or a *-style skill")
    return problems


def _delegated_owner(owner: str) -> bool:
    """Whether an owner is one of the scopes verification defers to instead of owning itself."""
    return owner in {"development-cycle", "adr"} or owner.endswith("-style")
