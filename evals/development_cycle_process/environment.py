"""Per-run environment hook for development-cycle process suites: install the fake GitHub Gateway."""

import json
import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Protocol

from evals.development_cycle_process.fake_gh_gw import (
    LOG_ENV,
    SCENARIO_ENV,
    install_fake_delegate_task,
    install_fake_gh,
    install_fake_gh_gw,
    scenario_for,
)
from evals.development_cycle_process.task import Task, TaskKind


class RunDirectoryView(Protocol):
    """The part of a live run directory this hook reads."""

    @property
    def root(self) -> Path:
        """The run directory's root."""


def prepare_run(task: Task, directory: RunDirectoryView) -> None:
    """Write the task's gateway scenario and install the fake `gh-gw` in a run-local bin directory."""
    install_fake_gh_gw(directory.root / "fake-bin")
    install_fake_gh(directory.root / "fake-bin")
    if task.kind is TaskKind.ISSUE_DISPATCH:
        install_fake_delegate_task(directory.root / "fake-bin")
    state = directory.root / "fake-gh-gw"
    state.mkdir(parents=True, exist_ok=True)
    (state / "scenario.json").write_text(json.dumps(scenario_for(task), indent=2) + "\n", encoding="utf-8")


def child_environment(directory: RunDirectoryView, environment: Mapping[str, str]) -> dict[str, str]:
    """Put the fake `gh-gw` first on PATH and point it at this run's scenario and invocation log."""
    entries = [
        str(directory.root / "fake-bin"),
        str(Path(sys.executable).parent),
        environment.get("PATH", ""),
    ]
    state = directory.root / "fake-gh-gw"
    return {
        "PATH": os.pathsep.join(entry for entry in entries if entry),
        SCENARIO_ENV: str(state / "scenario.json"),
        LOG_ENV: str(state / "invocations.jsonl"),
    }
