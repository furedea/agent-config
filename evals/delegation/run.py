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
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import asdict, replace
from pathlib import Path

from evals.delegation import grading
from evals.delegation.runtime import (
    DEFAULT_SKILL,
    DEFAULT_TASKS,
    REPO_ROOT,
    RESULTS_FILE,
    ChildSettings,
    RunDirectory,
    RunRecord,
    _prepare_run,
    _workspace_files,
    child_command,
    child_environment,
    install_fake_t3_mcp,
    mcp_config,
    scenario_for,
)
from evals.delegation.task import Task, load_tasks
from evals.isolation import stop_group
from evals.run import DEFAULT_EFFORT, DEFAULT_MAX_TURNS, DEFAULT_MODEL, DEFAULT_TIMEOUT_SECONDS
from evals.task import Split
from evals.transcript import Transcript

__all__ = ["RunDirectory", "child_environment", "install_fake_t3_mcp", "mcp_config", "scenario_for"]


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
