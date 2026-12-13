"""Eval tasks: a fixture repository, the request an agent receives, and the files that grade the result.

A task directory holds `task.toml` (`split`, `kind`, `prompt`, and the optional `expect_hypothesis`), `repo/`
(copied into the run's workspace),
`acceptance/` (tests the agent never sees), `structure/` (for a refactoring, hidden tests of the requested
structure), `solution/src/` (a reference implementation; a task the fixture already satisfies has none),
`alternatives/<name>/src/` (other correct implementations the hidden tests must accept), `near-misses/<name>/src/`
(for a refactoring, implementations that keep behavior but skip the requested structure), and `wrong/<name>/src/`
(plausible implementations that pass the fixture's tests but break one requirement of the request).
"""

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

TASK_FILE = "task.toml"


class Split(StrEnum):
    """Which part of the eval set a task belongs to; `test` stays unseen until the final measurement."""

    TRAIN = "train"
    VAL = "val"
    TEST = "test"


class TaskKind(StrEnum):
    """What the request asks for, which decides the development path the agent should take."""

    FEATURE = "feature"
    BUGFIX = "bugfix"
    REFACTOR = "refactor"
    SATISFIED = "satisfied"

    @property
    def has_gap(self) -> bool:
        """Whether current behavior falls short of the request, so the run must start from a failing test."""
        return self in {TaskKind.FEATURE, TaskKind.BUGFIX}


@dataclass(frozen=True, slots=True)
class Task:
    """One eval task, named after its directory."""

    name: str
    split: Split
    kind: TaskKind
    prompt: str
    directory: Path
    # Whether the request states an invariant, so the run must write a Hypothesis property test for it.
    expect_hypothesis: bool = False

    @property
    def repo(self) -> Path:
        """The fixture repository copied into each run's workspace."""
        return self.directory / "repo"

    @property
    def existing_tests(self) -> Path:
        """The fixture's own tests, run from the task directory so the workspace copy cannot hide a regression."""
        return self.repo / "tests"

    @property
    def acceptance(self) -> Path:
        """The hidden tests that decide whether the requested behavior holds."""
        return self.directory / "acceptance"

    @property
    def structure(self) -> Path:
        """For a refactoring, hidden tests that check the requested change of structure in the final code."""
        return self.directory / "structure"

    @property
    def solution(self) -> Path:
        """A reference implementation, holding `src/`, that passes the acceptance tests."""
        return self.directory / "solution"

    @property
    def alternatives(self) -> tuple[Path, ...]:
        """Other correct implementations, each holding `src/`, that the hidden tests must also accept."""
        return _subdirectories(self.directory / "alternatives")

    @property
    def near_misses(self) -> tuple[Path, ...]:
        """For a refactoring, behavior-preserving implementations that skip the requested structure."""
        return _subdirectories(self.directory / "near-misses")

    @property
    def wrong_implementations(self) -> tuple[Path, ...]:
        """Each plausible wrong implementation, holding `src/`, in name order."""
        return _subdirectories(self.directory / "wrong")


def _subdirectories(directory: Path) -> tuple[Path, ...]:
    if not directory.is_dir():
        return ()
    return tuple(sorted(path for path in directory.iterdir() if path.is_dir()))


def load_task(directory: Path) -> Task:
    """Read a task directory, rejecting an unknown split or kind and a missing prompt."""
    with (directory / TASK_FILE).open("rb") as file:
        data = tomllib.load(file)
    expect_hypothesis = data.get("expect_hypothesis", False)
    if not isinstance(expect_hypothesis, bool):
        raise ValueError(f"expect_hypothesis must be a boolean in {directory}")
    return Task(
        name=directory.name,
        split=Split(data["split"]),
        kind=TaskKind(data["kind"]),
        prompt=data["prompt"],
        directory=directory,
        expect_hypothesis=expect_hypothesis,
    )


def load_tasks(root: Path) -> tuple[Task, ...]:
    """Read every task directory below `root` in name order."""
    return tuple(load_task(path.parent) for path in sorted(root.glob(f"*/{TASK_FILE}")))
