"""Prepare the isolated workspace, fake T3 MCP server, and child environment for one delegation eval run."""

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Self

from evals.delegation.task import Task, TaskKind, UnavailableReason
from evals.isolation import isolated_environment

DELEGATION_ROOT = Path(__file__).resolve().parent
EVALS_ROOT = DELEGATION_ROOT.parent
REPO_ROOT = EVALS_ROOT.parent
DEFAULT_TASKS = DELEGATION_ROOT / "tasks"
DEFAULT_SKILL = REPO_ROOT / "agents/skills/delegation"
COMPANION_SKILL = "development-cycle"
GLOBAL_INSTRUCTIONS = REPO_ROOT / "agents/AGENTS.md"
FAKE_T3_MCP_SOURCE = DELEGATION_ROOT / "fake_t3_mcp.py"
FAKE_T3_STORE_SOURCE = DELEGATION_ROOT / "fake_t3_store.py"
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
    """Copy the fake T3 MCP server script and its state helper into `directory`."""
    directory.mkdir(parents=True, exist_ok=True)
    lines = FAKE_T3_MCP_SOURCE.read_text(encoding="utf-8").splitlines(keepends=True)
    if lines and lines[0].startswith("#!"):
        lines[0] = f"#!{sys.executable}\n"
    target = directory / "server.py"
    target.write_text("".join(lines), encoding="utf-8")
    target.chmod(0o755)
    (directory / FAKE_T3_STORE_SOURCE.name).write_text(
        FAKE_T3_STORE_SOURCE.read_text(encoding="utf-8"), encoding="utf-8"
    )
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
