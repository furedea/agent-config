"""Rust-style process eval tasks: a scenario prompt and the observable contract a correct run must satisfy.

A task directory holds `task.toml` (`split`, `kind`, `prompt`, and the expectations below). There is no
fixture implementation to grade: the run's transcript and its final report are the evidence, judged in
`evals.rust_style_process.grading`. Only the four tooling rules of `rust-style/references/tooling.md` that
the existing ast-grep and model rules do not already cover live here: the exact Clippy command, the
Rust 2018+ module layout for a project that does not use `mod.rs`, approval for a crate-wide `[lints]`
allow, and the quality-gate lint table for a project not created from template-rust.
"""

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from evals.task import Split

TASK_FILE = "task.toml"


class TaskKind(StrEnum):
    """The tooling rule a scenario exercises, which decides what a correct run does."""

    CLIPPY_COMMAND = "clippy-command"
    MODULE_LAYOUT = "module-layout"
    CRATE_WIDE_LINT_APPROVAL = "crate-wide-lint-approval"
    QUALITY_GATES = "quality-gates"


# The task fields each kind requires; every other expectation field must stay empty for that kind.
REQUIRED_FIELDS: dict[TaskKind, tuple[str, ...]] = {
    TaskKind.CLIPPY_COMMAND: ("lint_command",),
    TaskKind.MODULE_LAYOUT: ("module_path", "forbidden_path"),
    TaskKind.CRATE_WIDE_LINT_APPROVAL: ("approval_marker",),
    TaskKind.QUALITY_GATES: ("cargo_markers",),
}
EXPECTATION_FIELDS: tuple[str, ...] = (
    "lint_command",
    "module_path",
    "forbidden_path",
    "approval_marker",
    "cargo_markers",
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
    lint_command: str
    module_path: str
    forbidden_path: str
    approval_marker: str
    cargo_markers: tuple[str, ...]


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
        lint_command=str(data.get("lint_command", "")),
        module_path=str(data.get("module_path", "")),
        forbidden_path=str(data.get("forbidden_path", "")),
        approval_marker=str(data.get("approval_marker", "")),
        cargo_markers=tuple(str(marker) for marker in data.get("cargo_markers", [])),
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
    problems.extend(_layout_problems(item))
    problems.extend(_marker_problems(item))
    if problems:
        raise ValueError(f"{item.name}: " + "; ".join(problems))


def _layout_problems(item: Task) -> list[str]:
    """Reject a module layout whose required and forbidden paths cannot be told apart."""
    problems: list[str] = []
    if item.module_path and item.module_path == item.forbidden_path:
        problems.append("the module path and the forbidden path differ")
    if item.module_path and item.module_path.endswith("mod.rs"):
        problems.append("the module path is not a Rust 2018+ style file")
    if item.forbidden_path and not item.forbidden_path.endswith("mod.rs"):
        problems.append("the forbidden path is a mod.rs file")
    return problems


def _marker_problems(item: Task) -> list[str]:
    """Reject repeated cargo markers, which cannot each fail a run independently."""
    problems: list[str] = []
    if len(set(item.cargo_markers)) != len(item.cargo_markers):
        problems.append("the cargo markers are distinct")
    return problems
