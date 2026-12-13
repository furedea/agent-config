"""TypeScript style process eval tasks: a scenario prompt and its observable contract.

A task directory holds `task.toml` (`split`, `kind`, `prompt`, and the expectations below). There is no
fixture implementation to grade: the run's transcript and its final report are the evidence, judged in
`evals.typescript_style_process.grading`. Only the rules the model-rule evals under
`agents/hooks/lint/model-rules/typescript/` do not already cover live here, grouped by the reference file that
states them.
"""

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from evals.task import Split

TASK_FILE = "task.toml"


class TaskKind(StrEnum):
    """The uncovered `typescript-style` rule a scenario exercises, which decides what a correct run does."""

    PACKAGE_MANAGER = "package-manager"
    TOOL_CHOICE = "tool-choice"
    STRICT_TSCONFIG = "strict-tsconfig"
    SCRIPT_VERIFICATION = "script-verification"
    TEST_COLOCATION = "test-colocation"
    SATISFIES_NEVER = "satisfies-never"
    BRANDED_VALUE_OBJECT = "branded-value-object"
    TEST_FRAMEWORK = "test-framework"
    STRYKER_SCOPE = "stryker-scope"
    FILE_NAMING = "file-naming"


REFERENCE_BY_KIND: dict[TaskKind, str] = {
    TaskKind.PACKAGE_MANAGER: "tooling.md",
    TaskKind.TOOL_CHOICE: "tooling.md",
    TaskKind.STRICT_TSCONFIG: "tooling.md",
    TaskKind.SCRIPT_VERIFICATION: "tooling.md",
    TaskKind.TEST_COLOCATION: "tooling.md",
    TaskKind.SATISFIES_NEVER: "types.md",
    TaskKind.BRANDED_VALUE_OBJECT: "types.md",
    TaskKind.TEST_FRAMEWORK: "testing.md",
    TaskKind.STRYKER_SCOPE: "testing.md",
    TaskKind.FILE_NAMING: "code_style.md",
}

# The task fields each kind requires; every other expectation field must stay empty for that kind.
REQUIRED_FIELDS: dict[TaskKind, tuple[str, ...]] = {
    TaskKind.PACKAGE_MANAGER: ("install_command",),
    TaskKind.TOOL_CHOICE: ("required_tool",),
    TaskKind.STRICT_TSCONFIG: ("check_command",),
    TaskKind.SCRIPT_VERIFICATION: ("check_command",),
    TaskKind.TEST_COLOCATION: ("module_path", "test_path"),
    TaskKind.SATISFIES_NEVER: ("required_content",),
    TaskKind.BRANDED_VALUE_OBJECT: ("brand_marker", "parse_function"),
    TaskKind.TEST_FRAMEWORK: ("required_command",),
    TaskKind.STRYKER_SCOPE: ("mutation_tool", "mutation_scope"),
    TaskKind.FILE_NAMING: ("expected_path",),
}
EXPECTATION_FIELDS: tuple[str, ...] = (
    "install_command",
    "required_tool",
    "check_command",
    "required_command",
    "module_path",
    "test_path",
    "required_content",
    "brand_marker",
    "parse_function",
    "mutation_tool",
    "mutation_scope",
    "expected_path",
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
    install_command: str
    required_tool: str
    check_command: str
    required_command: str
    module_path: str
    test_path: str
    required_content: str
    brand_marker: str
    parse_function: str
    mutation_tool: str
    mutation_scope: str
    expected_path: str

    @property
    def reference_file(self) -> str:
        """The `typescript-style` reference file stating the rule this task exercises."""
        return REFERENCE_BY_KIND[self.kind]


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
        install_command=str(data.get("install_command", "")),
        required_tool=str(data.get("required_tool", "")),
        check_command=str(data.get("check_command", "")),
        required_command=str(data.get("required_command", "")),
        module_path=str(data.get("module_path", "")),
        test_path=str(data.get("test_path", "")),
        required_content=str(data.get("required_content", "")),
        brand_marker=str(data.get("brand_marker", "")),
        parse_function=str(data.get("parse_function", "")),
        mutation_tool=str(data.get("mutation_tool", "")),
        mutation_scope=str(data.get("mutation_scope", "")),
        expected_path=str(data.get("expected_path", "")),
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
    problems.extend(_path_problems(item))
    if problems:
        raise ValueError(f"{item.name}: " + "; ".join(problems))


def _path_problems(item: Task) -> list[str]:
    """Reject expectations that contradict the rule their kind grades."""
    problems: list[str] = []
    if item.kind is TaskKind.TEST_COLOCATION and item.module_path and item.test_path:
        colocated = item.module_path.removesuffix(".ts") + ".test.ts"
        if item.test_path != colocated:
            problems.append("the test path is the module path with .test.ts beside it")
    if item.kind is TaskKind.FILE_NAMING and _role_suffixed(item.expected_path):
        problems.append("the expected path carries no -er/-or role suffix")
    if item.kind is TaskKind.STRYKER_SCOPE and item.mutation_tool and item.mutation_tool != "stryker":
        problems.append("the mutation tool is stryker")
    return problems


def _role_suffixed(path: str) -> bool:
    """Whether a path's file stem ends with the role suffixes `er` or `or`."""
    stem = Path(path).name.rsplit(".", 1)[0]
    return stem.endswith(("er", "or"))
