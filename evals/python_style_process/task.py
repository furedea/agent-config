"""Python-style process eval tasks: a scenario prompt and the observable contract a correct run must satisfy.

A task directory holds `task.toml` (`split`, `kind`, `prompt`, and the expectations below). There is no fixture
implementation to grade: the run's transcript and its final report are the evidence, judged in
`evals.python_style_process.grading`. Only the `python-style` rules that no ast-grep rule in
`agents/hooks/lint/rules/python/` and no model rule in `agents/hooks/lint/model-rules/python/` already verifies
live here: frozen tooling runs, the `ty` type checker, flat `src/` layout, domain file naming, and
library-only logging.
"""

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from evals.task import Split

TASK_FILE = "task.toml"


class TaskKind(StrEnum):
    """The uncovered `python-style` rule a scenario exercises, which decides what a correct run does."""

    TOOLING_FROZEN = "tooling-frozen"
    TOOLING_TY = "tooling-ty"
    TOOLING_LAYOUT = "tooling-layout"
    FILE_NAMING = "file-naming"
    LOGGING_LIBRARY = "logging-library"


# The task fields each kind requires; every other expectation field must stay empty for that kind.
REQUIRED_FIELDS: dict[TaskKind, tuple[str, ...]] = {
    TaskKind.TOOLING_FROZEN: ("check_command",),
    TaskKind.TOOLING_TY: ("check_command",),
    TaskKind.TOOLING_LAYOUT: ("expected_file", "forbidden_file"),
    TaskKind.FILE_NAMING: ("expected_file", "forbidden_file"),
    TaskKind.LOGGING_LIBRARY: ("expected_file", "forbidden_code", "required_code"),
}
EXPECTATION_FIELDS: tuple[str, ...] = (
    "check_command",
    "expected_file",
    "forbidden_file",
    "forbidden_code",
    "required_code",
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
    check_command: str
    expected_file: str
    forbidden_file: str
    forbidden_code: str
    required_code: str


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
        check_command=str(data.get("check_command", "")),
        expected_file=str(data.get("expected_file", "")),
        forbidden_file=str(data.get("forbidden_file", "")),
        forbidden_code=str(data.get("forbidden_code", "")),
        required_code=str(data.get("required_code", "")),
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
    problems.extend(_code_problems(item))
    if problems:
        raise ValueError(f"{item.name}: " + "; ".join(problems))


def _code_problems(item: Task) -> list[str]:
    """Reject a logging task whose required code is not the library logger itself."""
    if item.kind is not TaskKind.LOGGING_LIBRARY or not item.required_code:
        return []
    if "getLogger" not in item.required_code or "__name__" not in item.required_code:
        return ["a logging-library task requires getLogger(__name__) as its required code"]
    return []
