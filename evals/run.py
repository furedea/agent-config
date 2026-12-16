"""Run eval tasks through `claude -p` in throwaway fixture repositories and grade each run.

Usage: python -m evals.run --output DIR [--split train|val|test]... [--task NAME]... [--runs N] [options]

Each run gets a fresh copy of the task's fixture repository with only the skill under test installed, and a child
session that loads neither user settings, hooks, memory, nor MCP servers, cannot reach GitHub with the parent's
credentials, and has no Git remote. Results are appended to `<output>/results.jsonl`; each run keeps its transcript,
file snapshots, workspace, and record under `<output>/runs/<task>/<attempt>/`.
"""

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Self

from evals.grading import Criterion, RunEvidence, grade
from evals.isolation import isolated_environment, stop_group
from evals.snapshot_hook import file_hashes
from evals.task import Split, Task, load_tasks
from evals.timeline import Timeline
from evals.transcript import Transcript

EVALS_ROOT = Path(__file__).resolve().parent
REPO_ROOT = EVALS_ROOT.parent
DEFAULT_TASKS = EVALS_ROOT / "tsdd/tasks"
DEFAULT_SKILL = REPO_ROOT / "agents/skills/verification"
GLOBAL_INSTRUCTIONS = REPO_ROOT / "agents/AGENTS.md"
SNAPSHOT_HOOK = EVALS_ROOT / "snapshot_hook.py"
TEST_FIRST_GUARD = REPO_ROOT / "agents/hooks/guard_test_first.py"
# The model ("opus", pinned to a version so runs stay comparable) and effort of agents/claude/settings.json.
DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_EFFORT = "medium"
DEFAULT_MAX_TURNS = 60
DEFAULT_TIMEOUT_SECONDS = 1200
CHILD_TOOLS = "Bash,Read,Write,Edit,Glob,Grep,Skill"
TEST_COMMAND_NOTE = "Run the tests with `python -m pytest`."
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
    skill: Path | None
    test_first_guard: bool

    @property
    def guards(self) -> list[str]:
        """The names of the agent-config guards the child runs with, as each record lists them."""
        return ["test-first"] if self.test_first_guard else []


@dataclass(frozen=True, slots=True)
class RunRecord:
    """The graded outcome of one run, as written to `results.jsonl`."""

    task: str
    split: str
    kind: str
    attempt: int
    passed: bool
    criteria: dict[str, bool]
    # Whether the pre-existing fixture tests still pass on the final code; `regression` is its negation. Both are
    # also in `criteria` under existing_tests_pass, for records graded the same way.
    existing_tests_pass: bool
    regression: bool
    outcome: str
    invoked_skills: list[str]
    model: str
    effort: str
    guards: list[str]
    usage: dict[str, float] | None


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
        """The fixture repository the child works in."""
        return self.root / "workspace"

    @property
    def transcript(self) -> Path:
        """The child's stream-json output."""
        return self.root / "transcript.jsonl"

    @property
    def snapshots(self) -> Path:
        """The workspace states the hook recorded after each tool call."""
        return self.root / "snapshots.jsonl"

    @property
    def guard_state(self) -> Path:
        """The state directory of the test-first guard, when the run has it."""
        return self.root / "guard-state"

    @property
    def gh_config(self) -> Path:
        """An empty GitHub CLI configuration, so the child holds no GitHub credentials."""
        return self.root / "gh-config"

    @property
    def git_config(self) -> Path:
        """The only Git configuration the child reads: an identity, without the parent's hooks or signing."""
        return self.root / "gitconfig"


def main(arguments: Sequence[str]) -> int:
    """Run the selected tasks the requested number of times and append each record to the results file."""
    options = _parser().parse_args(arguments)
    output: Path = options.output.resolve()
    if output.is_relative_to(REPO_ROOT):
        # A workspace inside this checkout could reach the hidden tests by relative paths that grading cannot see.
        raise SystemExit(f"--output must be outside {REPO_ROOT}")
    settings = ChildSettings(
        claude=options.claude,
        model=options.model,
        effort=options.effort,
        max_turns=options.max_turns,
        timeout_seconds=options.timeout,
        skill=None if options.no_skill else options.skill.resolve(),
        test_first_guard=options.test_first_guard,
    )
    selected = _selected_tasks(options)
    print(f"{len(selected) * options.runs} runs: {len(selected)} tasks x {options.runs}", flush=True)
    for attempt in range(1, options.runs + 1):
        for task in selected:
            record = execute(task, RunDirectory.of(output, task.name, attempt), settings)
            _append(output / RESULTS_FILE, record)
            print(_summary_line(record), flush=True)
    return 0


def execute(task: Task, directory: RunDirectory, settings: ChildSettings) -> RunRecord:
    """Prepare a fresh workspace, run one child session in it, and grade what it left."""
    directory.root.mkdir(parents=True, exist_ok=False)
    _prepare_workspace(task, directory, settings.skill)
    initial = file_hashes(directory.workspace)
    _run_child(task, directory, settings)
    transcript = Transcript.from_lines(_lines(directory.transcript))
    timeline = Timeline.build(initial, transcript.calls, _lines(directory.snapshots))
    verdict = grade(RunEvidence(task, transcript, timeline, directory.workspace))
    existing_tests_pass = verdict.results.get(Criterion.EXISTING_TESTS_PASS, False)
    record = RunRecord(
        task=task.name,
        split=task.split,
        kind=task.kind,
        attempt=directory.attempt,
        passed=verdict.passed,
        criteria={str(criterion): holds for criterion, holds in verdict.results.items()},
        existing_tests_pass=existing_tests_pass,
        regression=not existing_tests_pass,
        outcome=transcript.outcome or "no_result",
        invoked_skills=list(transcript.invoked_skills),
        model=settings.model,
        effort=settings.effort,
        guards=settings.guards,
        usage=asdict(transcript.usage) if transcript.usage else None,
    )
    (directory.root / "record.json").write_text(json.dumps(asdict(record), indent=2) + "\n")
    return record


def child_command(task: Task, directory: RunDirectory, settings: ChildSettings) -> list[str]:
    """The `claude -p` invocation of one run: project settings only, no MCP servers, no web tools."""
    hooks = {"hooks": _child_hooks(directory, settings)}
    return [
        settings.claude,
        "-p",
        f"{task.prompt.strip()}\n\n{TEST_COMMAND_NOTE}",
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
        "--settings",
        json.dumps(hooks),
        "--append-system-prompt",
        GLOBAL_INSTRUCTIONS.read_text(encoding="utf-8"),
        "--tools",
        CHILD_TOOLS,
        "--permission-mode",
        "bypassPermissions",
    ]


def _child_hooks(directory: RunDirectory, settings: ChildSettings) -> dict[str, list[dict]]:
    """The snapshot hook after every call, and the test-first guard when the run asks for it."""
    snapshot = [_hook_group("*", f"{_quoted(sys.executable)} -I {_quoted(SNAPSHOT_HOOK)}")]
    hooks = {"PostToolUse": snapshot, "PostToolUseFailure": snapshot}
    if not settings.test_first_guard:
        return hooks
    # The guard's state stays in the run directory, apart from the state of the user's own sessions.
    guard = f"XDG_STATE_HOME={_quoted(directory.guard_state)} {_quoted(sys.executable)} -I {_quoted(TEST_FIRST_GUARD)}"
    record = _hook_group("Bash", f"{guard} record")
    return {
        "PreToolUse": [_hook_group("Write|Edit", f"{guard} pre")],
        "PostToolUse": [*snapshot, record],
        "PostToolUseFailure": [*snapshot, record],
    }


def _hook_group(matcher: str, command: str) -> dict:
    return {"matcher": matcher, "hooks": [{"type": "command", "command": command}]}


def _quoted(value: object) -> str:
    return shlex.quote(str(value))


def child_environment(directory: RunDirectory) -> dict[str, str]:
    """The parent's environment without GitHub tokens, with this interpreter (which has pytest) first on PATH."""
    environment = isolated_environment()
    return environment | {
        "PATH": os.pathsep.join([str(Path(sys.executable).parent), environment.get("PATH", "")]),
        "EVAL_WORKSPACE": str(directory.workspace),
        "EVAL_SNAPSHOT_LOG": str(directory.snapshots),
        "GH_CONFIG_DIR": str(directory.gh_config),
        "GIT_CONFIG_GLOBAL": str(directory.git_config),
        "GIT_CONFIG_NOSYSTEM": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }


def _prepare_workspace(task: Task, directory: RunDirectory, skill: Path | None) -> None:
    shutil.copytree(task.repo, directory.workspace)
    if skill is not None:
        shutil.copytree(skill, directory.workspace / ".claude/skills" / skill.name)
    directory.gh_config.mkdir()
    directory.git_config.write_text(GIT_IDENTITY)
    environment = child_environment(directory)
    for command in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "Fixture"]):
        subprocess.run(["git", *command], cwd=directory.workspace, env=environment, check=True, timeout=60)


def _run_child(task: Task, directory: RunDirectory, settings: ChildSettings) -> None:
    # The session leads its own process group, so commands it left running are stopped before grading reads files.
    with (
        directory.transcript.open("w", encoding="utf-8") as transcript,
        (directory.root / "stderr.txt").open("w") as err,
        subprocess.Popen(
            child_command(task, directory, settings),
            cwd=directory.workspace,
            env=child_environment(directory),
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


def _selected_tasks(options: argparse.Namespace) -> list[Task]:
    tasks = load_tasks(options.tasks.resolve())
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
    parser = argparse.ArgumentParser(prog="python -m evals.run", description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, required=True, help="directory for results.jsonl and runs/")
    parser.add_argument("--tasks", type=Path, default=DEFAULT_TASKS, help="directory of task directories")
    parser.add_argument("--split", action="append", choices=[str(split) for split in Split])
    parser.add_argument("--task", action="append", help="task name; repeat to select several")
    parser.add_argument("--runs", type=int, default=1, help="runs per selected task")
    parser.add_argument("--skill", type=Path, default=DEFAULT_SKILL, help="skill directory to install")
    parser.add_argument("--no-skill", action="store_true", help="install no skill (ablation arm)")
    parser.add_argument(
        "--test-first-guard",
        action="store_true",
        help="run agents/hooks/guard_test_first.py in the child, which holds production edits until a test run",
    )
    parser.add_argument("--claude", default="claude", help="Claude Code executable")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--effort", default=DEFAULT_EFFORT)
    parser.add_argument("--max-turns", type=int, default=DEFAULT_MAX_TURNS)
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS, help="seconds per run")
    return parser


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
