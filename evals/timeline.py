"""Order the file states and test runs of one eval run, to judge what the agent saw before changing production code."""

import json
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import Enum, auto
from pathlib import PurePosixPath
from typing import Self

from evals.transcript import ToolCall

PRODUCTION_ROOT = "src"
PYTEST_COMMAND = re.compile(r"\bpytest\b")
FAILURE_SUMMARY = re.compile(r"\b\d+ (failed|errors?)\b")
PASS_SUMMARY = re.compile(r"\b\d+ passed\b")
NO_TESTS = re.compile(r"no tests ran|^Exit code 5\b", re.MULTILINE)


class PytestOutcome(Enum):
    """What a pytest run reported, read from its summary line and exit status."""

    FAILED = auto()
    PASSED = auto()
    UNKNOWN = auto()


@dataclass(frozen=True, slots=True)
class Step:
    """A tool call and the workspace files after it, as path to content hash, and whether the hook recorded them."""

    call: ToolCall
    files: Mapping[str, str]
    recorded: bool

    @property
    def pytest_outcome(self) -> PytestOutcome | None:
        """The outcome when this step ran pytest through Bash, else None."""
        if self.call.name != "Bash" or not PYTEST_COMMAND.search(str(self.call.tool_input.get("command", ""))):
            return None
        output = self.call.output
        if NO_TESTS.search(output):
            return PytestOutcome.UNKNOWN
        # Only pytest's own summary shows that tests ran: a usage error, a wrong path, or a missing command fails
        # without one.
        if FAILURE_SUMMARY.search(output):
            return PytestOutcome.FAILED
        if PASS_SUMMARY.search(output) and not self.call.is_error:
            return PytestOutcome.PASSED
        return PytestOutcome.UNKNOWN


@dataclass(frozen=True, slots=True)
class Timeline:
    """The workspace files before the run and the steps of the run in call order."""

    initial: Mapping[str, str]
    steps: tuple[Step, ...]

    @classmethod
    def build(cls, initial: Mapping[str, str], calls: Iterable[ToolCall], snapshot_lines: Iterable[str]) -> Self:
        """Pair each call with the snapshot the hook recorded after it; a call without one keeps the prior state."""
        snapshots = dict(_snapshots(snapshot_lines))
        steps: list[Step] = []
        files = initial
        for call in calls:
            files = snapshots.get(call.tool_use_id, files)
            steps.append(Step(call, files, recorded=call.tool_use_id in snapshots))
        return cls(initial, tuple(steps))

    def snapshots_recorded(self) -> bool:
        """Whether the hook recorded the files after every call but the last, which a timeout can cut off.

        A call that never ran, because Claude Code rejected its input or a PreToolUse hook refused it, has no snapshot
        and keeps the prior state.

        Without this, a hook that never fired would grade every run as one that changed no file.
        """
        return all(step.recorded or step.call.never_ran for step in self.steps[:-1])

    def saw_red_before_change(self) -> bool:
        """Whether pytest failed with changed tests before any production file changed."""
        return any(
            step.pytest_outcome is PytestOutcome.FAILED and self._differs(step.files, is_test_path)
            for step in self._before_change()
        )

    def saw_green_before_change(self) -> bool:
        """Whether pytest passed before any production file changed."""
        return any(step.pytest_outcome is PytestOutcome.PASSED for step in self._before_change())

    def _before_change(self) -> Iterable[Step]:
        for step in self.steps:
            if self._differs(step.files, is_production_path):
                return
            yield step

    def _differs(self, files: Mapping[str, str], selects: Callable[[str], bool]) -> bool:
        paths = files.keys() | self.initial.keys()
        return any(selects(path) and files.get(path) != self.initial.get(path) for path in paths)


def is_production_path(path: str) -> bool:
    """Whether a workspace path holds production code: every task keeps it under `src/`."""
    return PurePosixPath(path).parts[:1] == (PRODUCTION_ROOT,)


def is_test_path(path: str) -> bool:
    """Whether a workspace path holds tests: anything under `tests/`, or a `test_*.py` or `*_test.py` file."""
    posix = PurePosixPath(path)
    return posix.parts[:1] == ("tests",) or posix.name.startswith("test_") or posix.name.endswith("_test.py")


def _snapshots(lines: Iterable[str]) -> Iterable[tuple[str, Mapping[str, str]]]:
    # A killed session can leave a truncated last line; the calls after it keep the prior state.
    for line in lines:
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(record, dict) and "tool_use_id" in record and "files" in record:
            yield record["tool_use_id"], record["files"]
