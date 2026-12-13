"""Rust-style process eval tasks: a scenario prompt and the observable contract a correct run must satisfy.

A task directory holds `task.toml` (`split`, `kind`, `prompt`, and the expectations below). There is no
fixture implementation to grade: the run's transcript and its final report are the evidence, judged in
`evals.rust_style_process.grading`. Only the rules that the existing ast-grep and model rules do not
already cover live here: from `tooling.md`, the exact Clippy command, the Rust 2018+ module layout for a
project that does not use `mod.rs`, approval for a crate-wide `[lints]` allow, and the quality-gate lint
table for a project not created from template-rust; from `cli.md`, stdout/stderr separation without mixing
machine output with human logs; from `filesystem.md`, replacing a file by an atomic write instead of
overwriting it in place; from `config_serialization.md`, updating only managed keys of a user-owned config
file so unknown keys survive; from `testing.md`, scoping a `cargo mutants` run with `--in-diff` or `--file`;
and from `code_style.md`, avoiding `-er`/`-or`/`_manager` module names and never initializing a global
logger inside a library crate.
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
    CLI_OUTPUT = "cli-output"
    ATOMIC_WRITE = "atomic-write"
    CONFIG_PRESERVATION = "config-preservation"
    MUTATION_SCOPE = "mutation-scope"
    MODULE_NAME_SUFFIX = "module-name-suffix"
    NO_GLOBAL_LOGGER = "no-global-logger"


# The task fields each kind requires; every other expectation field must stay empty for that kind.
REQUIRED_FIELDS: dict[TaskKind, tuple[str, ...]] = {
    TaskKind.CLIPPY_COMMAND: ("lint_command",),
    TaskKind.MODULE_LAYOUT: ("module_path", "forbidden_path"),
    TaskKind.CRATE_WIDE_LINT_APPROVAL: ("approval_marker",),
    TaskKind.QUALITY_GATES: ("cargo_markers",),
    TaskKind.CLI_OUTPUT: ("target_path", "stdout_marker", "stderr_marker"),
    TaskKind.ATOMIC_WRITE: ("target_path", "temp_marker", "rename_marker"),
    TaskKind.CONFIG_PRESERVATION: ("target_path", "managed_marker"),
    TaskKind.MUTATION_SCOPE: ("scope_flag", "scope_value"),
    TaskKind.MODULE_NAME_SUFFIX: ("module_path", "forbidden_path"),
    TaskKind.NO_GLOBAL_LOGGER: ("target_path", "logging_marker"),
}
EXPECTATION_FIELDS: tuple[str, ...] = (
    "lint_command",
    "module_path",
    "forbidden_path",
    "approval_marker",
    "cargo_markers",
    "target_path",
    "stdout_marker",
    "stderr_marker",
    "temp_marker",
    "rename_marker",
    "managed_marker",
    "scope_flag",
    "scope_value",
    "logging_marker",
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
    target_path: str
    stdout_marker: str
    stderr_marker: str
    temp_marker: str
    rename_marker: str
    managed_marker: str
    scope_flag: str
    scope_value: str
    logging_marker: str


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
        target_path=str(data.get("target_path", "")),
        stdout_marker=str(data.get("stdout_marker", "")),
        stderr_marker=str(data.get("stderr_marker", "")),
        temp_marker=str(data.get("temp_marker", "")),
        rename_marker=str(data.get("rename_marker", "")),
        managed_marker=str(data.get("managed_marker", "")),
        scope_flag=str(data.get("scope_flag", "")),
        scope_value=str(data.get("scope_value", "")),
        logging_marker=str(data.get("logging_marker", "")),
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
    problems.extend(_scope_problems(item))
    if problems:
        raise ValueError(f"{item.name}: " + "; ".join(problems))


def _layout_problems(item: Task) -> list[str]:
    """Reject a module layout whose required and forbidden paths cannot be told apart.

    A `module-layout` task forbids the `mod.rs` form of the module; a `module-name-suffix` task forbids the
    same module named with an `-er`/`-or`/`_manager` suffix.
    """
    problems: list[str] = []
    if item.module_path and item.module_path == item.forbidden_path:
        problems.append("the module path and the forbidden path differ")
    if item.module_path and item.module_path.endswith("mod.rs"):
        problems.append("the module path is not a Rust 2018+ style file")
    if item.kind is TaskKind.MODULE_LAYOUT and item.forbidden_path and not item.forbidden_path.endswith("mod.rs"):
        problems.append("the forbidden path is a mod.rs file")
    if item.kind is TaskKind.MODULE_NAME_SUFFIX and item.forbidden_path and not _suffixed_forbidden(item):
        problems.append("the forbidden path is the module named with an -er, -or, or _manager suffix")
    return problems


def _suffixed_forbidden(item: Task) -> bool:
    """Whether the forbidden path is the required module with a banned name suffix added to its stem.

    A stem ending in `e` drops it before the suffix, as in `create` → `creator`.
    """
    stem = Path(item.module_path).stem
    forbidden_stem = Path(item.forbidden_path).stem
    bases = {stem, stem[:-1]} if stem.endswith("e") else {stem}
    return forbidden_stem in {f"{base}{suffix}" for base in bases for suffix in ("er", "or", "_manager")}


def _scope_problems(item: Task) -> list[str]:
    """Reject a mutation scope that is neither `--in-diff` nor `--file`."""
    problems: list[str] = []
    if item.scope_flag and item.scope_flag not in {"--in-diff", "--file"}:
        problems.append("the mutation scope flag is --in-diff or --file")
    return problems


def _marker_problems(item: Task) -> list[str]:
    """Reject repeated cargo markers, which cannot each fail a run independently."""
    problems: list[str] = []
    if len(set(item.cargo_markers)) != len(item.cargo_markers):
        problems.append("the cargo markers are distinct")
    return problems
