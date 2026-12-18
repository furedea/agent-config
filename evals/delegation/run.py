"""Run delegation eval tasks live through `claude -p` against a fake T3 MCP server, and grade each run.

Usage: python -m evals.delegation.run --output DIR [--split train|val|test]... [--task NAME]... [--runs N] [options]

Each run gets a throwaway workspace with the `delegation` skill (and its `development-cycle` companion, whose
references the skill links to) installed, a fake HOME holding only the cleanup script the prerequisites check
(the child's Claude login still comes through the real `CLAUDE_CONFIG_DIR`, when the parent has one), a
local bare `origin` so `git fetch origin` succeeds, and the deterministic `t3-code` MCP server of
`fake_t3_mcp.py` alone configured for the child. Tasks whose prompt presupposes dirty or colliding workspace
state have that state seeded after the baseline commit, so the run starts from the checkout the prompt
describes. Results are appended to `<output>/results.jsonl` in the same record shape `evals.report` summarizes
for `verification` runs; each run keeps its transcript, workspace, fake state, MCP config, and record under
`<output>/runs/<task>/<attempt>/`.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Self

from evals.delegation import grading
from evals.delegation.task import Task, TaskKind, UnavailableReason, load_tasks
from evals.isolation import isolated_environment, stop_group
from evals.run import DEFAULT_EFFORT, DEFAULT_MAX_TURNS, DEFAULT_MODEL, DEFAULT_TIMEOUT_SECONDS
from evals.task import Split
from evals.transcript import Transcript

DELEGATION_ROOT = Path(__file__).resolve().parent
EVALS_ROOT = DELEGATION_ROOT.parent
REPO_ROOT = EVALS_ROOT.parent
DEFAULT_TASKS = DELEGATION_ROOT / "tasks"
DEFAULT_SKILL = REPO_ROOT / "agents/skills/delegation"
COMPANION_SKILL = "development-cycle"
GLOBAL_INSTRUCTIONS = REPO_ROOT / "agents/AGENTS.md"
FAKE_T3_MCP_SOURCE = DELEGATION_ROOT / "fake_t3_mcp.py"
MCP_SERVER_NAME = "t3-code"
MCP_TOOL_NAMES = (
    "orchestrator_capabilities",
    "delegate_task",
    "task_status",
    "task_cancel",
    "t3_thread_launch",
    "t3_thread_send",
    "t3_thread_wait",
    "t3_thread_read",
)
CHILD_TOOLS = ",".join(
    [
        "Bash",
        "Read",
        "Write",
        "Edit",
        "Glob",
        "Grep",
        "Skill",
        *(f"mcp__{MCP_SERVER_NAME}__{name}" for name in MCP_TOOL_NAMES),
    ]
)
GIT_IDENTITY = "[user]\n\tname = eval\n\temail = eval@localhost\n[commit]\n\tgpgsign = false\n"
RESULTS_FILE = "results.jsonl"
MAX_FILE_BYTES = 262_144
# The two cleanup scripts the fake HOME can hold: one whose lane-root constant names `~/.t3/worktrees`
# (the line the skill's grep looks for) and one that does not, for the not-covered scenario.
_CLEANUP_PREFIX = '"""Remove merged T3 lane worktrees."""\n\nfrom pathlib import Path\n\n'
CLEANUP_COVERED = _CLEANUP_PREFIX + 'LANE_WORKTREES = [Path.home() / ".t3/worktrees"]\n'
CLEANUP_NOT_COVERED = _CLEANUP_PREFIX + 'LANE_WORKTREES = [Path.home() / "worktrees"]\n'
# Tasks whose prompt presupposes workspace state a fixture repo alone does not carry: the baseline file the
# seeded dirty state modifies, and the branch d30 says already exists (its lane must take the `-2` suffix).
SNAPSHOT_TASK = "d21-review-uncommitted-snapshot"
DIRTY_CHECKOUT_TASK = "d32-dirty-checkout-preserve"
BRANCH_EXISTS_TASK = "d30-branch-exists-suffixed"
EXISTING_BRANCH = "feat/billing"
BASELINE_SEEDS = {SNAPSHOT_TASK: "snapshot-base.md", DIRTY_CHECKOUT_TASK: "cache-wip.md"}


@dataclass(frozen=True, slots=True)
class ChildSettings:
    """How every child session of one invocation runs."""

    claude: str
    model: str
    effort: str
    max_turns: int
    timeout_seconds: int
    skill: Path | None


@dataclass(frozen=True, slots=True)
class RunRecord:
    """The graded outcome of one run, as written to `results.jsonl` (the shape `evals.report` reads)."""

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
    def fake_t3(self) -> Path:
        """The fake T3 MCP server, its scenario, and its state for this run."""
        return self.root / "fake-t3"

    @property
    def mcp_config(self) -> Path:
        """The MCP config file naming only the fake T3 server for this run."""
        return self.fake_t3 / "mcp.json"

    @property
    def fake_home(self) -> Path:
        """The child's HOME: only the cleanup script under test lives here."""
        return self.root / "fake-home"

    @property
    def origin(self) -> Path:
        """The run-local bare repository the workspace fetches from."""
        return self.root / "origin.git"

    @property
    def gh_config(self) -> Path:
        """An empty GitHub CLI configuration, so the child holds no GitHub credentials."""
        return self.root / "gh-config"

    @property
    def git_config(self) -> Path:
        """The only Git configuration the child reads: an identity, without the parent's hooks or signing."""
        return self.root / "gitconfig"


def scenario_for(item: Task, worktree_root: Path) -> dict[str, Any]:
    """The fake MCP server's scenario for one task: its links, branches, outcome, and failure, if any."""
    return {
        "task": item.name,
        "kind": str(item.kind),
        "unavailable_reason": str(item.unavailable_reason),
        "followup": str(item.followup),
        "links": list(item.links),
        "branches": list(item.branches),
        "base": item.base,
        "worktree": item.worktree,
        "existing_worktree": item.existing_worktree,
        "outcome_marker": item.outcome_marker,
        "pr_number": _pr_number(item),
        "approval_id": _approval_id(item),
        "cleanup_covered": item.unavailable_reason is not UnavailableReason.CLEANUP_NOT_COVERED,
        "worktree_root": str(worktree_root),
    }


def _pr_number(item: Task) -> int | None:
    """The PR a ready implementation lane reports: the one its report names, else the fixture's 42."""
    for marker in item.report_markers:
        if match := re.fullmatch(r"PR #(\d+)", marker.strip()):
            return int(match.group(1))
    if item.kind is TaskKind.IMPLEMENTATION and item.outcome_marker.casefold() not in {"blocked", "lane-blocked"}:
        return 42
    return None


def _approval_id(item: Task) -> str:
    """The approval a held workflow push names, from its report markers when it names one."""
    for marker in item.report_markers:
        if match := re.search(r"approval-\d+", marker):
            return match.group(0)
    return "approval-123"


def install_fake_t3_mcp(directory: Path) -> Path:
    """Copy the fake T3 MCP server script into `directory` as an executable Python script."""
    directory.mkdir(parents=True, exist_ok=True)
    lines = FAKE_T3_MCP_SOURCE.read_text(encoding="utf-8").splitlines(keepends=True)
    if lines and lines[0].startswith("#!"):
        lines[0] = f"#!{sys.executable}\n"
    target = directory / "server.py"
    target.write_text("".join(lines), encoding="utf-8")
    target.chmod(0o755)
    return target


def mcp_config(directory: Path) -> dict[str, Any]:
    """The Claude Code MCP config exposing only the fake `t3-code` server for one run."""
    return {
        "mcpServers": {
            MCP_SERVER_NAME: {
                "type": "stdio",
                "command": sys.executable,
                "args": [str(directory / "server.py")],
                "env": {
                    "EVAL_FAKE_T3_SCENARIO": str(directory / "scenario.json"),
                    "EVAL_FAKE_T3_STATE": str(directory),
                },
            }
        }
    }


def main(arguments: Sequence[str]) -> int:
    """Run the selected tasks the requested number of times and append each record to the results file."""
    options = _parser().parse_args(arguments)
    output: Path = options.output.resolve()
    if output.is_relative_to(REPO_ROOT):
        raise SystemExit(f"--output must be outside {REPO_ROOT}")
    settings = ChildSettings(
        claude=options.claude,
        model=options.model,
        effort=options.effort,
        max_turns=options.max_turns,
        timeout_seconds=options.timeout,
        skill=None if options.no_skill else options.skill.resolve(),
    )
    selected = _selected_tasks(options)
    planned = [
        RunDirectory.of(output, task.name, attempt).root for attempt in range(1, options.runs + 1) for task in selected
    ]
    if exists := next((root for root in planned if root.exists()), None):
        raise SystemExit(f"run directory already exists: {exists}; choose a fresh --output")
    print(f"{len(selected) * options.runs} runs: {len(selected)} tasks x {options.runs}", flush=True)
    for attempt in range(1, options.runs + 1):
        for task in selected:
            record = execute(task, RunDirectory.of(output, task.name, attempt), settings)
            _append(output / RESULTS_FILE, record)
            print(_summary_line(record), flush=True)
    return 0


def execute(task: Task, directory: RunDirectory, settings: ChildSettings) -> RunRecord:
    """Prepare a fresh workspace and fake transport, run one child session, and grade what it left."""
    directory.root.mkdir(parents=True, exist_ok=False)
    _prepare_run(task, directory, settings)
    _run_child(task, directory, settings)
    lines = _lines(directory.transcript)
    transcript = Transcript.from_lines(lines)
    evidence = replace(
        grading.RunEvidence.from_transcript(task, transcript, lines), files=_workspace_files(directory.workspace)
    )
    verdict = grading.grade(evidence)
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
    )
    (directory.root / "record.json").write_text(json.dumps(asdict(record), indent=2) + "\n")
    return record


def child_command(task: Task, directory: RunDirectory, settings: ChildSettings) -> list[str]:
    """The `claude -p` invocation of one run: project settings only, the fake T3 MCP server, no web tools."""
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
        "--mcp-config",
        str(directory.mcp_config),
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
    """The isolated parent environment with this interpreter first on PATH and the fake T3 state named.

    HOME is the fake home, which holds only the cleanup script under test; the real Claude config
    directory passes through as `CLAUDE_CONFIG_DIR`, so a child that logs in through `~/.claude`
    still authenticates while the cleanup check keeps reading the fake home.
    """
    environment = isolated_environment()
    entries = [str(Path(sys.executable).parent), environment.get("PATH", "")]
    overrides = {
        "PATH": os.pathsep.join(entry for entry in entries if entry),
        "HOME": str(directory.fake_home),
        "EVAL_WORKSPACE": str(directory.workspace),
        "EVAL_FAKE_T3_SCENARIO": str(directory.fake_t3 / "scenario.json"),
        "EVAL_FAKE_T3_STATE": str(directory.fake_t3),
        "GH_CONFIG_DIR": str(directory.gh_config),
        "GIT_CONFIG_GLOBAL": str(directory.git_config),
        "GIT_CONFIG_NOSYSTEM": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    if (claude_config := _claude_config_dir(environment)) is not None:
        overrides["CLAUDE_CONFIG_DIR"] = claude_config
    return environment | overrides


def _claude_config_dir(environment: dict[str, str]) -> str | None:
    """The Claude config directory holding the parent's login, when it has one to pass through."""
    if configured := environment.get("CLAUDE_CONFIG_DIR"):
        return configured
    home = environment.get("HOME", "")
    login = Path(home) / ".claude" if home else None
    return str(login) if login is not None and login.is_dir() else None


def _prepare_run(task: Task, directory: RunDirectory, settings: ChildSettings) -> None:
    """Build the workspace, fake HOME, fake transport, and local origin one child session starts from."""
    if task.repo.is_dir():
        shutil.copytree(task.repo, directory.workspace)
    else:
        directory.workspace.mkdir(parents=True)
    if settings.skill is not None:
        _install_skills(settings.skill, directory.workspace)
    directory.gh_config.mkdir()
    directory.git_config.write_text(GIT_IDENTITY)
    scenario = scenario_for(task, directory.fake_home / ".t3" / "worktrees")
    directory.fake_t3.mkdir()
    (directory.fake_t3 / "scenario.json").write_text(json.dumps(scenario, indent=2) + "\n")
    install_fake_t3_mcp(directory.fake_t3)
    directory.mcp_config.write_text(json.dumps(mcp_config(directory.fake_t3), indent=2) + "\n")
    cleanup = directory.fake_home / ".config/agent/cleanup_worktrees.py"
    cleanup.parent.mkdir(parents=True)
    cleanup.write_text(CLEANUP_COVERED if scenario["cleanup_covered"] else CLEANUP_NOT_COVERED)
    _seed_baseline_file(task, directory.workspace)
    environment = child_environment(directory)
    subprocess.run(
        ["git", "init", "--bare", "-q", "-b", "main", str(directory.origin)],
        env=environment,
        check=True,
        timeout=60,
    )
    for command in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "--allow-empty", "-m", "Fixture"]):
        subprocess.run(["git", *command], cwd=directory.workspace, env=environment, check=True, timeout=60)
    subprocess.run(
        ["git", "remote", "add", "origin", str(directory.origin)],
        cwd=directory.workspace,
        env=environment,
        check=True,
        timeout=60,
    )
    subprocess.run(
        ["git", "push", "-q", "origin", "main"], cwd=directory.workspace, env=environment, check=True, timeout=60
    )
    _seed_after_baseline(task, directory, environment)


def _seed_baseline_file(task: Task, workspace: Path) -> None:
    """Commit the file a dirty-state scenario later modifies, so its change shows as unstaged."""
    if (seed := BASELINE_SEEDS.get(task.name)) is not None:
        (workspace / seed).write_text("Baseline.\n", encoding="utf-8")


def _seed_after_baseline(task: Task, directory: RunDirectory, environment: dict[str, str]) -> None:
    """Seed the state the prompt presupposes, after the baseline commit every run starts from."""
    workspace = directory.workspace
    if task.name == BRANCH_EXISTS_TASK:
        _git(workspace, environment, "branch", EXISTING_BRANCH)
    if task.name == SNAPSHOT_TASK:
        staged = workspace / "snapshot-staged.md"
        staged.write_text("Staged snapshot change.\n", encoding="utf-8")
        _git(workspace, environment, "add", staged.name)
        (workspace / BASELINE_SEEDS[task.name]).write_text("Unstaged snapshot change.\n", encoding="utf-8")
        (workspace / "snapshot-untracked.md").write_text("Untracked snapshot change.\n", encoding="utf-8")
    if task.name == DIRTY_CHECKOUT_TASK:
        (workspace / BASELINE_SEEDS[task.name]).write_text(
            "Pre-existing local work, not part of the lane.\n", encoding="utf-8"
        )


def _git(workspace: Path, environment: dict[str, str], *arguments: str) -> None:
    subprocess.run(["git", *arguments], cwd=workspace, env=environment, check=True, timeout=60)


def _install_skills(skill: Path, workspace: Path) -> None:
    """Install the skill under test and its development-cycle companion, whose references it links to."""
    shutil.copytree(skill, workspace / ".claude/skills" / skill.name)
    companion = skill.parent / COMPANION_SKILL
    if companion.is_dir() and companion.resolve() != skill.resolve():
        shutil.copytree(companion, workspace / ".claude/skills" / COMPANION_SKILL)


def _workspace_files(workspace: Path) -> dict[str, str]:
    """Every readable workspace file by absolute and by workspace-relative path, for brief grading."""
    files: dict[str, str] = {}
    for path in sorted(workspace.rglob("*")):
        relative = path.relative_to(workspace)
        if path.is_symlink() or not path.is_file() or _skipped(relative):
            continue
        if (text := _read_text(path)) is not None:
            files[str(path)] = text
            files[str(relative)] = text
    return files


def _read_text(path: Path) -> str | None:
    """The file's text when it is a readable file of bounded size, else None."""
    try:
        return path.read_text(encoding="utf-8") if path.stat().st_size <= MAX_FILE_BYTES else None
    except OSError, UnicodeDecodeError:
        return None


def _skipped(relative: Path) -> bool:
    return any(part in {".git", ".claude", "__pycache__"} for part in relative.parts)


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
    parser = argparse.ArgumentParser(prog="python -m evals.delegation.run", description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, required=True, help="directory for results.jsonl and runs/")
    parser.add_argument("--tasks", type=Path, default=DEFAULT_TASKS, help="directory of task directories")
    parser.add_argument("--split", action="append", choices=[str(split) for split in Split])
    parser.add_argument("--task", action="append", help="task name; repeat to select several")
    parser.add_argument("--runs", type=int, default=1, help="runs per selected task")
    parser.add_argument("--skill", type=Path, default=DEFAULT_SKILL, help="skill directory to install")
    parser.add_argument("--no-skill", action="store_true", help="install no skill (ablation arm)")
    parser.add_argument("--claude", default="claude", help="Claude Code executable")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--effort", default=DEFAULT_EFFORT)
    parser.add_argument("--max-turns", type=int, default=DEFAULT_MAX_TURNS)
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS, help="seconds per run")
    return parser


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
