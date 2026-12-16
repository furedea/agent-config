"""Run one Trigger or Process eval suite live through `claude -p` and grade each run.

The grading stays deterministic: every suite grades the transcript the same way its offline tests do.

Usage: python -m evals.live_run --suite NAME --output DIR [--split train|val|test]...
[--task NAME]... [--runs N] [options]

A suite is an `evals/<name>_trigger` or `evals/<name>_process` package whose `task.py` loads prompt-only tasks
and whose `grading.py` judges a transcript (a Process grader reads it through `RunEvidence.from_transcript`, a
Trigger grader takes the task and transcript directly), so a live run and the offline tests judge the same
evidence the same way. Each run starts in a throwaway workspace holding no fixture files beyond a task's own
`repo/` when it has one, with every skill under `agents/skills/` installed, because a Trigger run may need to
load the owning skill rather than the one under test. The child loads no user settings, hooks, memory, or MCP
servers, and holds no GitHub credential; its Claude login comes from the parent's environment (in CI, the
`CLAUDE_CODE_OAUTH_TOKEN` the workflow passes). Results are appended to `<output>/results.jsonl` in the shape
`evals.report` reads; the exit status is 1 when any run fails, so CI can gate on it.
"""

import argparse
import importlib
import json
import os
import shutil
import subprocess
import sys
import threading
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path
from types import ModuleType
from typing import Protocol, Self

from evals.isolation import isolated_environment, stop_group
from evals.run import DEFAULT_EFFORT, DEFAULT_MAX_TURNS, DEFAULT_MODEL, DEFAULT_TIMEOUT_SECONDS
from evals.skill_suites import EVALS_ROOT as SUITES_ROOT
from evals.skill_suites import discover_suites
from evals.task import Split
from evals.transcript import Transcript

REPO_ROOT = SUITES_ROOT.parent
SKILLS_ROOT = REPO_ROOT / "agents/skills"
GLOBAL_INSTRUCTIONS = REPO_ROOT / "agents/AGENTS.md"
CHILD_TOOLS = "Bash,Read,Write,Edit,Glob,Grep,Skill"
GIT_IDENTITY = "[user]\n\tname = eval\n\temail = eval@localhost\n[commit]\n\tgpgsign = false\n"
RESULTS_FILE = "results.jsonl"


@dataclass(frozen=True, slots=True)
class ChildSettings:
    """How every child session of one invocation runs."""

    claude: str
    model: str
    effort: str
    max_turns: int
    timeout_seconds: int


@dataclass(frozen=True, slots=True)
class RunRecord:
    """The graded outcome of one run, as written to `results.jsonl`."""

    task: str
    split: str
    kind: str
    attempt: int
    passed: bool
    criteria: dict[str, bool]
    outcome: str
    invoked_skills: list[str]
    model: str
    effort: str
    guards: list[str]
    usage: dict[str, float] | None
    tool_calls: int = 0

    @property
    def turns(self) -> int:
        """The number of turns the run used, or 0 when it recorded no usage."""
        return int(self.usage.get("turns", 0)) if self.usage else 0

    @property
    def results(self) -> dict[str, bool]:
        """The criterion results under the name grading uses."""
        return self.criteria


@dataclass(frozen=True, slots=True)
class RunDirectory:
    """The files of one run below `<output>/runs/<task>/<attempt>/`."""

    root: Path
    attempt: int

    @classmethod
    def of(cls, output: Path, task_name: str, attempt: int) -> Self:
        """The directory of run `attempt` (counted from 1) of a task."""
        return cls(output / "runs" / task_name / str(attempt), attempt)

    @property
    def workspace(self) -> Path:
        """The throwaway workspace the child starts from."""
        return self.root / "workspace"

    @property
    def transcript(self) -> Path:
        """The child's stream-json output."""
        return self.root / "transcript.jsonl"

    @property
    def gh_config(self) -> Path:
        """An empty GitHub CLI configuration, so the child holds no GitHub credentials."""
        return self.root / "gh-config"

    @property
    def git_config(self) -> Path:
        """The only Git configuration the child reads: an identity, without the parent's hooks or signing."""
        return self.root / "gitconfig"


class EvalTask(Protocol):
    """The fields every suite's task carries, whatever its own kind or expectation fields are."""

    name: str
    split: Split
    kind: StrEnum
    prompt: str
    directory: Path


class GradedRun(Protocol):
    """The verdict every suite's grader returns: per-criterion results and their conjunction."""

    passed: bool
    results: Mapping[object, bool]


@dataclass(frozen=True, slots=True)
class Suite:
    """One suite's task loader and grader, imported from its package."""

    name: str
    tasks_root: Path
    task_module: ModuleType
    grading_module: ModuleType
    environment_module: ModuleType | None = None

    @classmethod
    def load(cls, name: str) -> Self:
        """Import suite `name`, rejecting one that is not an existing Trigger/Process suite."""
        known = discover_suites(SUITES_ROOT)
        if name not in known:
            raise SystemExit(f"unknown eval suite: {name!r} (known suites: {', '.join(known)})")
        return cls(
            name=name,
            tasks_root=SUITES_ROOT / name / "tasks",
            task_module=importlib.import_module(f"evals.{name}.task"),
            grading_module=importlib.import_module(f"evals.{name}.grading"),
            environment_module=_optional_module(f"evals.{name}.environment"),
        )

    def grade(self, task: EvalTask, transcript: Transcript, lines: Sequence[str]) -> GradedRun:
        """Grade one run with the suite's grader, from the evidence shape its `RunEvidence` declares."""
        evidence_type = self.grading_module.RunEvidence
        if hasattr(evidence_type, "from_transcript"):
            evidence = evidence_type.from_transcript(task, transcript, lines)
        else:
            evidence = evidence_type(task, transcript)
        verdict: GradedRun = self.grading_module.grade(evidence)
        return verdict

    def run(self, task: EvalTask, directory: RunDirectory, settings: ChildSettings) -> RunRecord:
        """Prepare a fresh workspace, run one child session in it, and grade its transcript."""
        directory.root.mkdir(parents=True, exist_ok=False)
        _prepare_workspace(task, directory)
        self._prepare_environment(task, directory)
        _run_child(ChildRun(task, directory, settings, self))
        lines = _lines(directory.transcript)
        transcript = Transcript.from_lines(lines)
        verdict = self.grade(task, transcript, lines)
        record = RunRecord(
            task=task.name,
            split=str(task.split),
            kind=str(task.kind),
            attempt=directory.attempt,
            passed=verdict.passed,
            criteria={str(criterion): holds for criterion, holds in verdict.results.items()},
            outcome=transcript.outcome or "no_result",
            invoked_skills=list(transcript.invoked_skills),
            model=settings.model,
            effort=settings.effort,
            guards=[],
            usage=asdict(transcript.usage) if transcript.usage else None,
            tool_calls=len(transcript.calls),
        )
        (directory.root / "record.json").write_text(json.dumps(asdict(record), indent=2) + "\n")
        return record

    def _prepare_environment(self, task: EvalTask, directory: RunDirectory) -> None:
        """Run the suite's optional per-run preparation hook, when its environment module provides one."""
        if self.environment_module is not None and hasattr(self.environment_module, "prepare_run"):
            self.environment_module.prepare_run(task, directory)

    def environment(self, directory: RunDirectory, environment: dict[str, str]) -> dict[str, str]:
        """Apply the suite's optional child-environment hook to the runner's isolated environment."""
        if self.environment_module is None or not hasattr(self.environment_module, "child_environment"):
            return environment
        return environment | self.environment_module.child_environment(directory, environment)


@dataclass(frozen=True, slots=True)
class ChildRun:
    """One child session's task, run directory, settings, and suite environment hook."""

    task: EvalTask
    directory: RunDirectory
    settings: ChildSettings
    suite: Suite


def _optional_module(name: str) -> ModuleType | None:
    """Import an optional suite hook module, returning None only when that module itself is absent."""
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as error:
        if error.name == name:
            return None
        raise


def main(arguments: Sequence[str]) -> int:
    """Run the selected tasks of one suite the requested number of times; exit 1 when any run fails."""
    options = _parser().parse_args(arguments)
    output: Path = options.output.resolve()
    if output.is_relative_to(REPO_ROOT):
        raise SystemExit(f"--output must be outside {REPO_ROOT}")
    suite = Suite.load(options.suite)
    settings = ChildSettings(
        claude=options.claude,
        model=options.model,
        effort=options.effort,
        max_turns=options.max_turns,
        timeout_seconds=options.timeout,
    )
    selected = _selected_tasks(suite, options)
    existing = [
        RunDirectory.of(output, task.name, attempt).root for attempt in range(1, options.runs + 1) for task in selected
    ]
    if exists := next((root for root in existing if root.exists()), None):
        raise SystemExit(f"run directory already exists: {exists}; choose a fresh --output")
    print(f"{len(selected) * options.runs} runs: {len(selected)} tasks x {options.runs} ({suite.name})", flush=True)
    coordinator = _RunCoordinator(
        output=output,
        suite=suite,
        settings=settings,
        options=options,
        lock=threading.Lock(),
        stop_event=threading.Event(),
    )
    planned = [(attempt, task) for attempt in range(1, options.runs + 1) for task in selected]
    _execute_planned(planned, coordinator, options.concurrency)
    return 1 if coordinator.failed or coordinator.aborted or coordinator.stop_event.is_set() else 0


def _execute_planned(planned: Sequence[tuple[int, EvalTask]], coordinator: _RunCoordinator, concurrency: int) -> None:
    if concurrency == 1:
        for attempt, task in planned:
            coordinator.run(attempt, task)
        return
    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        futures = [executor.submit(coordinator.run, attempt, task) for attempt, task in planned]
        for future in futures:
            future.result()


@dataclass(slots=True)
class _RunCoordinator:
    """Execute planned runs with bounded concurrency, retries, and early-stop guards."""

    output: Path
    suite: Suite
    settings: ChildSettings
    options: argparse.Namespace
    lock: threading.Lock
    stop_event: threading.Event
    consecutive_startup_failures: int = 0
    abort_announced: bool = False
    failed: bool = False
    aborted: bool = False

    def run(self, attempt: int, task: EvalTask) -> None:
        """Run one planned task, retrying failed non-startup runs when enabled."""
        if self.stop_event.is_set():
            with self.lock:
                self.aborted = True
            return
        record = self._run_once(task, RunDirectory.of(self.output, task.name, attempt))
        retries = 0
        while self._should_retry(record, retries):
            retries += 1
            directory = RunDirectory(self.output / f"{task.name}-run-{attempt}-retry-{retries}", attempt)
            record = self._run_once(task, directory)
        with self.lock:
            if not record.passed:
                self.failed = True
            if not record.passed and self.options.fail_fast:
                self.stop_event.set()

    def _should_retry(self, record: RunRecord, retries: int) -> bool:
        return (
            not record.passed
            and not _is_startup_failure(record)
            and retries < self.options.retry_failed
            and not self.stop_event.is_set()
        )

    def _run_once(self, task: EvalTask, directory: RunDirectory) -> RunRecord:
        record = self.suite.run(task, directory, self.settings)
        with self.lock:
            _append(self.output / RESULTS_FILE, record)
            print(_summary_line(record), flush=True)
            self._observe_startup_failure(record)
        return record

    def _observe_startup_failure(self, record: RunRecord) -> None:
        if not _is_startup_failure(record):
            self.consecutive_startup_failures = 0
            return
        self.consecutive_startup_failures += 1
        threshold = 1 if self.options.fail_fast else 2
        if self.consecutive_startup_failures >= threshold:
            self.stop_event.set()
            if not self.abort_announced:
                self.abort_announced = True
                print("ABORT: rate-limit or startup failure detected", flush=True)


def _is_startup_failure(record: RunRecord) -> bool:
    """Whether the run failed before completing, as a rate limit or startup error does."""
    return (
        not record.passed
        and record.turns <= 1
        and record.results.get("run_completed") is False
        and record.tool_calls == 0
    )


def child_command(task: EvalTask, settings: ChildSettings) -> list[str]:
    """The `claude -p` invocation of one run: project settings only, no MCP servers, no web tools."""
    return [
        settings.claude,
        "-p",
        task.prompt.strip(),
        "--output-format",
        "stream-json",
        "--verbose",
        "--model",
        settings.model,
        "--effort",
        settings.effort,
        "--max-turns",
        str(settings.max_turns),
        "--setting-sources",
        "project",
        "--strict-mcp-config",
        "--no-session-persistence",
        "--append-system-prompt",
        GLOBAL_INSTRUCTIONS.read_text(encoding="utf-8"),
        "--tools",
        CHILD_TOOLS,
        "--permission-mode",
        "bypassPermissions",
    ]


def child_environment(directory: RunDirectory) -> dict[str, str]:
    """The parent's environment without GitHub tokens, with this interpreter first on PATH.

    The parent's Claude authentication (a `CLAUDE_CODE_OAUTH_TOKEN` or a Claude config directory) passes
    through, so the child can start a session; GitHub credentials never do.
    """
    environment = isolated_environment()
    return environment | {
        "PATH": os.pathsep.join([str(Path(sys.executable).parent), environment.get("PATH", "")]),
        "EVAL_WORKSPACE": str(directory.workspace),
        "GH_CONFIG_DIR": str(directory.gh_config),
        "GIT_CONFIG_GLOBAL": str(directory.git_config),
        "GIT_CONFIG_NOSYSTEM": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }


def _prepare_workspace(task: EvalTask, directory: RunDirectory) -> None:
    """Start from the task's fixture files when it has any, install every skill, and commit the baseline."""
    fixture = task.directory / "repo"
    if fixture.is_dir():
        shutil.copytree(fixture, directory.workspace)
    else:
        directory.workspace.mkdir(parents=True)
    skills = (path for path in SKILLS_ROOT.iterdir() if path.is_dir() and not path.name.startswith("."))
    for skill in sorted(skills):
        shutil.copytree(skill, directory.workspace / ".claude/skills" / skill.name)
    directory.gh_config.mkdir()
    directory.git_config.write_text(GIT_IDENTITY)
    environment = child_environment(directory)
    for command in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "--allow-empty", "-m", "Fixture"]):
        subprocess.run(["git", *command], cwd=directory.workspace, env=environment, check=True, timeout=60)


def _run_child(run: ChildRun) -> None:
    task, directory, settings = run.task, run.directory, run.settings
    environment = run.suite.environment(directory, child_environment(directory))
    # The session leads its own process group, so commands it left running are stopped before grading reads files.
    with (
        directory.transcript.open("w", encoding="utf-8") as transcript,
        (directory.root / "stderr.txt").open("w") as err,
        subprocess.Popen(
            child_command(task, settings),
            cwd=directory.workspace,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=transcript,
            stderr=err,
            start_new_session=True,
        ) as session,
    ):
        try:
            session.wait(timeout=settings.timeout_seconds)
        except subprocess.TimeoutExpired:
            err.write(f"\nkilled after {settings.timeout_seconds} s\n")
        finally:
            stop_group(session)


def _selected_tasks(suite: Suite, options: argparse.Namespace) -> list[EvalTask]:
    """The suite's tasks matching the requested names and splits, in task order."""
    tasks = list(suite.task_module.load_tasks(suite.tasks_root))
    names = set(options.task or ())
    splits = {Split(split) for split in options.split or ()}
    selected = [task for task in tasks if (not names or task.name in names) and (not splits or task.split in splits)]
    unknown = names - {task.name for task in tasks}
    if unknown or not selected:
        raise SystemExit(f"no such task: {sorted(unknown)}" if unknown else "no task matches the selection")
    return selected


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def _append(results: Path, record: RunRecord) -> None:
    with results.open("a", encoding="utf-8") as file:
        file.write(json.dumps(asdict(record)) + "\n")


def _summary_line(record: RunRecord) -> str:
    failed = [criterion for criterion, holds in record.criteria.items() if not holds]
    turns = record.usage["turns"] if record.usage else "-"
    verdict = "PASS" if record.passed else "FAIL " + ",".join(failed)
    return f"{record.task} #{record.attempt} turns={turns} {verdict}"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m evals.live_run", description=__doc__.splitlines()[0])
    parser.add_argument("--suite", required=True, help="Trigger or Process suite directory under evals/")
    parser.add_argument("--output", type=Path, required=True, help="directory for results.jsonl and runs/")
    parser.add_argument("--split", action="append", choices=[str(split) for split in Split])
    parser.add_argument("--task", action="append", help="task name; repeat to select several")
    parser.add_argument("--runs", type=int, default=1, help="runs per selected task")
    parser.add_argument("--claude", default="claude", help="Claude Code executable")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--effort", default=DEFAULT_EFFORT)
    parser.add_argument("--max-turns", type=int, default=DEFAULT_MAX_TURNS)
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS, help="seconds per run")
    parser.add_argument("--concurrency", type=_at_least_one, default=1, help="tasks to run in parallel")
    parser.add_argument("--retry-failed", type=_non_negative, default=0, help="retries for a failed task")
    parser.add_argument("--fail-fast", action="store_true", help="stop after the first failed or startup-failing task")
    return parser


def _at_least_one(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be >= 1")
    return number


def _non_negative(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be >= 0")
    return number


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
