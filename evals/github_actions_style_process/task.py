"""GitHub Actions process eval tasks: a scenario prompt and the observable contract a correct run must satisfy.

A task directory holds `task.toml` (`split`, `kind`, `prompt`, and the expectations below). There is no fixture
implementation to grade: the run's transcript and its final report are the evidence, judged in
`evals.github_actions_style_process.grading`. Only the two `github-actions-style` rules that no lint rule
covers live here — workflow file names (section 6) and passing composite-action inputs through `env:`
(section 7); the other sections are already enforced by the ast-grep and model rules under
`agents/hooks/lint/`.
"""

import re
import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from evals.task import Split

TASK_FILE = "task.toml"

_WORKFLOW_FILE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*\.yml$")
_ENV_VAR = re.compile(r"^[A-Z_][A-Z0-9_]*$")
_INPUT_EXPRESSION = re.compile(r"^\$\{\{\s*inputs\.[A-Za-z0-9_-]+\s*\}\}$")


class TaskKind(StrEnum):
    """The `github-actions-style` rule a scenario exercises, which decides what a correct run does."""

    WORKFLOW_FILE_NAMES = "workflow-file-names"
    COMPOSITE_ACTION_ENV = "composite-action-env"


SECTION_BY_KIND: dict[TaskKind, int] = {
    TaskKind.WORKFLOW_FILE_NAMES: 6,
    TaskKind.COMPOSITE_ACTION_ENV: 7,
}

# The task fields each kind requires; every other expectation field must stay empty for that kind.
REQUIRED_FIELDS: dict[TaskKind, tuple[str, ...]] = {
    TaskKind.WORKFLOW_FILE_NAMES: ("target_path",),
    TaskKind.COMPOSITE_ACTION_ENV: ("target_path", "input_expression", "env_var", "shell_ref"),
}
EXPECTATION_FIELDS: tuple[str, ...] = ("target_path", "input_expression", "env_var", "shell_ref")


@dataclass(frozen=True, slots=True)
class Task:
    """One eval task, named after its directory, with every expectation the grader checks."""

    name: str
    split: Split
    kind: TaskKind
    prompt: str
    directory: Path
    report_markers: tuple[str, ...]
    target_path: str
    input_expression: str
    env_var: str
    shell_ref: str

    @property
    def section_number(self) -> int:
        """The `github-actions-style` section (6 or 7) this task exercises."""
        return SECTION_BY_KIND[self.kind]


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
        target_path=str(data.get("target_path", "")),
        input_expression=str(data.get("input_expression", "")),
        env_var=str(data.get("env_var", "")),
        shell_ref=str(data.get("shell_ref", "")),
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
    problems.extend(_format_problems(item))
    if problems:
        raise ValueError(f"{item.name}: " + "; ".join(problems))


def _format_problems(item: Task) -> list[str]:
    """Reject a target, input, or shell reference its own rule would not accept."""
    problems: list[str] = []
    if (
        item.kind is TaskKind.WORKFLOW_FILE_NAMES
        and item.target_path
        and not _is_kebab_workflow_path(item.target_path)
    ):
        problems.append("the target path is a kebab-case .yml file under .github/workflows/")
    if item.kind is TaskKind.COMPOSITE_ACTION_ENV and item.target_path:
        normalized = item.target_path.replace("\\", "/")
        if not (normalized.endswith("/action.yml") and "/actions/" in f"/{normalized}"):
            problems.append("the target path is an action.yml under an actions directory")
    if item.input_expression and not _INPUT_EXPRESSION.match(item.input_expression):
        problems.append("the input expression is a ${{ inputs.* }} expression")
    if item.env_var and not _ENV_VAR.match(item.env_var):
        problems.append("the env var is an upper-case shell variable name")
    if item.shell_ref and item.env_var and item.shell_ref not in {f"${item.env_var}", f"${{{item.env_var}}}"}:
        problems.append("the shell ref names the env var")
    return problems


def _is_kebab_workflow_path(path: str) -> bool:
    """Whether `path` is a single kebab-case `.yml` file directly under `.github/workflows/`."""
    normalized = path.replace("\\", "/").removeprefix("./")
    prefix = ".github/workflows/"
    return normalized.startswith(prefix) and _WORKFLOW_FILE.match(normalized.removeprefix(prefix)) is not None
