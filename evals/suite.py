"""Run pytest on a throwaway copy of a run's workspace, so grading never changes the files it judges."""

import shutil
import subprocess
import sys
import tempfile
from enum import IntEnum
from pathlib import Path

from evals.isolation import isolated_environment
from evals.task import Task

PYTEST = (sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider")
COPY_IGNORES = shutil.ignore_patterns(".git", ".claude", "__pycache__", ".pytest_cache", ".hypothesis")
ACCEPTANCE_DIRECTORY = "_acceptance"
PYTEST_CONFIG = "pytest.ini"
TIMEOUT_SECONDS = 300


class PytestExit(IntEnum):
    """The pytest exit statuses grading distinguishes; any other status counts as not passing."""

    OK = 0
    TESTS_FAILED = 1
    INTERRUPTED = 2


def own_tests_exit(workspace: Path, implementation: Path | None = None) -> int:
    """Run the workspace's own tests; with `implementation`, its `src/` replaces the workspace's first."""
    with tempfile.TemporaryDirectory() as temporary:
        copy = _copy(workspace, Path(temporary))
        if implementation is not None:
            shutil.rmtree(copy / "src", ignore_errors=True)
            shutil.copytree(implementation / "src", copy / "src", ignore=COPY_IGNORES)
        return _pytest(copy, ())


def acceptance_exit(workspace: Path, task: Task) -> int:
    """Run the hidden acceptance tests against the workspace's `src/` under the fixture's pytest configuration.

    Only the code is taken from the workspace, so no configuration or conftest file the agent wrote can skip or
    deselect the acceptance tests.
    """
    if not (workspace / "src").is_dir():
        return PytestExit.INTERRUPTED
    with tempfile.TemporaryDirectory() as temporary:
        copy = Path(temporary) / "workspace"
        shutil.copytree(workspace / "src", copy / "src", ignore=COPY_IGNORES)
        shutil.copy2(task.repo / PYTEST_CONFIG, copy / PYTEST_CONFIG)
        shutil.copytree(task.acceptance, copy / ACCEPTANCE_DIRECTORY)
        return _pytest(copy, (ACCEPTANCE_DIRECTORY,))


def _copy(workspace: Path, temporary: Path) -> Path:
    copy = temporary / "workspace"
    shutil.copytree(workspace, copy, ignore=COPY_IGNORES)
    return copy


def _pytest(directory: Path, arguments: tuple[str, ...]) -> int:
    try:
        completed = subprocess.run(
            [*PYTEST, *arguments],
            cwd=directory,
            capture_output=True,
            check=False,
            timeout=TIMEOUT_SECONDS,
            env=isolated_environment(),
        )
    except subprocess.TimeoutExpired:
        return PytestExit.INTERRUPTED
    return completed.returncode
