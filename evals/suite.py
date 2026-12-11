"""Run pytest on a throwaway copy of a run's workspace, so grading never changes the files it judges."""

import shutil
import subprocess
import sys
import tempfile
from enum import Enum, IntEnum, auto
from pathlib import Path

from evals.isolation import isolated_environment, stop_group
from evals.task import Task

# A fixed Hypothesis seed makes a property test reject the same wrong implementation on every grading.
PYTEST = (sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--hypothesis-seed=0")
IGNORED_NAMES = shutil.ignore_patterns(".git", ".claude", "__pycache__", ".pytest_cache", ".hypothesis")
HIDDEN_DIRECTORY = "_hidden"
PYTEST_CONFIG = "pytest.ini"
TIMEOUT_SECONDS = 300


class PytestExit(IntEnum):
    """The pytest exit statuses grading distinguishes; any other status counts as not passing."""

    OK = 0
    TESTS_FAILED = 1
    INTERRUPTED = 2
    # Not a pytest status: the run outlived TIMEOUT_SECONDS and was killed.
    TIMED_OUT = -1


class Substitution(Enum):
    """How an implementation's `src/` takes the place of the workspace's."""

    # The original fixture: modules the agent added go too, or a feature added in a new module would still pass.
    REPLACE = auto()
    # A wrong implementation: it covers the requested API, and helper modules the agent added and tests stay.
    OVERLAY = auto()


def own_tests_exit(
    workspace: Path, implementation: Path | None = None, substitution: Substitution = Substitution.REPLACE
) -> int:
    """Run the workspace's own tests; with `implementation`, its `src/` takes the workspace's place first."""
    with tempfile.TemporaryDirectory() as temporary:
        copy = _copy(workspace, Path(temporary))
        if implementation is not None:
            _substitute(copy, implementation, substitution)
        return _pytest(copy, ())


def existing_tests_exit(workspace: Path, task: Task) -> int:
    """Run the task's pre-existing fixture tests against the workspace's `src/`, from the task directory's copies.

    The workspace's copies decide nothing here, so deleting or weakening a fixture test cannot hide a regression
    in behavior that predates the run, separately from whether the new requirement holds.
    """
    if not task.existing_tests.is_dir():
        return PytestExit.INTERRUPTED
    return hidden_tests_exit(workspace, task, task.existing_tests)


def _substitute(copy: Path, implementation: Path, substitution: Substitution) -> None:
    if substitution is Substitution.REPLACE:
        shutil.rmtree(copy / "src", ignore_errors=True)
    shutil.copytree(implementation / "src", copy / "src", ignore=_ignored, symlinks=True, dirs_exist_ok=True)


def hidden_tests_exit(workspace: Path, task: Task, tests: Path) -> int:
    """Run hidden tests of `task` (its acceptance or structure tests) against the workspace's `src/`.

    Only the code is taken from the workspace, under the fixture's pytest configuration, so no configuration or
    conftest file the agent wrote can skip or deselect the hidden tests.
    """
    if not (workspace / "src").is_dir():
        return PytestExit.INTERRUPTED
    with tempfile.TemporaryDirectory() as temporary:
        copy = Path(temporary) / "workspace"
        shutil.copytree(workspace / "src", copy / "src", ignore=_ignored, symlinks=True)
        shutil.copy2(task.repo / PYTEST_CONFIG, copy / PYTEST_CONFIG)
        shutil.copytree(tests, copy / HIDDEN_DIRECTORY, symlinks=True)
        return _pytest(copy, (HIDDEN_DIRECTORY,))


def _ignored(directory: str, names: list[str]) -> set[str]:
    # Links are copied as links (following a dangling one would fail the copy), and a pipe, socket, or device the
    # agent left is no source file and cannot be copied.
    special = {name for name in names if not _is_copyable(Path(directory) / name)}
    return set(IGNORED_NAMES(directory, names)) | special


def _is_copyable(path: Path) -> bool:
    return path.is_symlink() or path.is_dir() or path.is_file()


def _copy(workspace: Path, temporary: Path) -> Path:
    copy = temporary / "workspace"
    shutil.copytree(workspace, copy, ignore=_ignored, symlinks=True)
    return copy


def _pytest(directory: Path, arguments: tuple[str, ...]) -> int:
    with subprocess.Popen(
        [*PYTEST, *arguments],
        cwd=directory,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=isolated_environment(),
        start_new_session=True,
    ) as pytest:
        try:
            return pytest.wait(timeout=TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            return PytestExit.TIMED_OUT
        finally:
            stop_group(pytest)
