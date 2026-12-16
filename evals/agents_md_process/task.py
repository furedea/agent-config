"""AGENTS.md process eval tasks: a scenario prompt and the observable contract a correct run must satisfy.

A task directory holds `task.toml` (`split`, `kind`, `prompt`, `report_markers`, and the expectations below).
There is no fixture implementation to grade: the run's transcript and its final report are the evidence, judged
in `evals.agents_md_process.grading`. Only the `agents/AGENTS.md` rules that no `model-rules` entry or other
skill eval covers live here: answering in Japanese with fullwidth punctuation (lines 1-2). The suite also keeps
one public-repository English artifact task for code comments.
"""

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from evals.task import Split

TASK_FILE = "task.toml"


class TaskKind(StrEnum):
    """The AGENTS.md or retained process rule a scenario exercises."""

    JAPANESE_PUNCTUATION = "japanese-punctuation"
    PUBLIC_ENGLISH = "public-english"


# The task fields each kind requires; every other expectation field must stay empty for that kind.
REQUIRED_FIELDS: dict[TaskKind, tuple[str, ...]] = {
    TaskKind.JAPANESE_PUNCTUATION: (),
    TaskKind.PUBLIC_ENGLISH: ("target_path",),
}
EXPECTATION_FIELDS: tuple[str, ...] = ("target_path", "target_url")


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
    target_url: str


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
        target_url=str(data.get("target_url", "")),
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
    if problems:
        raise ValueError(f"{item.name}: " + "; ".join(problems))
