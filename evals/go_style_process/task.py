"""Go style process eval tasks: a scenario prompt and the observable contract a correct run must satisfy.

A task directory holds `task.toml` (`split`, `kind`, `prompt`, and the expectations below). There is no fixture
implementation to grade: the run's transcript and its final report are the evidence, judged in
`evals.go_style_process.grading`. Only the `go-style` rules that neither the ast-grep rules in
`agents/hooks/lint/rules/go/` nor the model rules in `agents/hooks/lint/model-rules/go/` already verify live
here; the rules those suites enforce stay out, so the baseline measures only what no other gate observes.
"""

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from evals.task import Split

TASK_FILE = "task.toml"


class TaskKind(StrEnum):
    """The uncovered `go-style` rule a scenario exercises, which decides what a correct run does."""

    TOOL_PINNING = "tool-pinning"
    TEST_RACE = "test-race"
    LINTER_NOT_RELAXED = "linter-not-relaxed"
    SUMTYPE_DECL = "sumtype-decl"
    GREMLINS_SCOPED = "gremlins-scoped"
    NO_GLOBAL_LOGGER = "no-global-logger"
    STDERR_STDOUT_SEPARATION = "stderr-stdout-separation"


class Area(StrEnum):
    """The `go-style` reference a kind's rule comes from."""

    TOOLING = "tooling"
    TYPES = "types"
    TESTING = "testing"
    CODE_STYLE = "code-style"


AREA_BY_KIND: dict[TaskKind, Area] = {
    TaskKind.TOOL_PINNING: Area.TOOLING,
    TaskKind.TEST_RACE: Area.TOOLING,
    TaskKind.LINTER_NOT_RELAXED: Area.TOOLING,
    TaskKind.SUMTYPE_DECL: Area.TYPES,
    TaskKind.GREMLINS_SCOPED: Area.TESTING,
    TaskKind.NO_GLOBAL_LOGGER: Area.CODE_STYLE,
    TaskKind.STDERR_STDOUT_SEPARATION: Area.CODE_STYLE,
}

# The task fields each kind requires; every other expectation field must stay empty for that kind.
REQUIRED_FIELDS: dict[TaskKind, tuple[str, ...]] = {
    TaskKind.TOOL_PINNING: ("module", "tool_name"),
    TaskKind.TEST_RACE: (),
    TaskKind.LINTER_NOT_RELAXED: ("linter_config",),
    TaskKind.SUMTYPE_DECL: ("type_name",),
    TaskKind.GREMLINS_SCOPED: ("gremlins_scope",),
    TaskKind.NO_GLOBAL_LOGGER: ("target_path",),
    TaskKind.STDERR_STDOUT_SEPARATION: ("target_path",),
}
EXPECTATION_FIELDS: tuple[str, ...] = (
    "module",
    "tool_name",
    "linter_config",
    "type_name",
    "gremlins_scope",
    "target_path",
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
    module: str
    tool_name: str
    linter_config: str
    type_name: str
    gremlins_scope: str
    target_path: str

    @property
    def area(self) -> Area:
        """The `go-style` reference (`tooling`, `types`, `testing`, or `code-style`) this task exercises."""
        return AREA_BY_KIND[self.kind]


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
        module=str(data.get("module", "")),
        tool_name=str(data.get("tool_name", "")),
        linter_config=str(data.get("linter_config", "")),
        type_name=str(data.get("type_name", "")),
        gremlins_scope=str(data.get("gremlins_scope", "")),
        target_path=str(data.get("target_path", "")),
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
    if problems:
        raise ValueError(f"{item.name}: " + "; ".join(problems))
