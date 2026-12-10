#!/usr/bin/env -S python3 -IB
"""Hold a production edit until a test run has seen the current tests.

TSDD wants a new test seen failing (Red) before the code that makes it pass, and a passing suite (Green) before a
refactoring. Either way some run must have seen the tests as they are now, so a Write or Edit of a Python module in a
project with tests is denied when this session has not run pytest there since the tests last changed. Which outcome
the run had is the agent's to read. `record` runs after each Bash call and remembers, per session and project, the
tests a pytest run saw, by their content; `pre` runs before an edit. Production code edited through Bash is not held.
"""

import fnmatch
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "lib"))

import hook_decision
from hook_decision import Verdict

PYTHON_DEFAULTS = json.loads((ROOT / "rules/related_test_defaults.json").read_text())["python"]
TEST_GLOBS = (*PYTHON_DEFAULTS["self_test_globs"], "conftest.py")
EXCLUDED_DIRECTORIES = frozenset({*PYTHON_DEFAULTS["exclude_dirs"], ".git", "site-packages"})
# A virtual environment keeps this file at its root, whatever the directory is called.
VIRTUAL_ENVIRONMENT_MARKER = "pyvenv.cfg"
EDIT_TOOLS = frozenset({"Write", "Edit"})
SHELL_TOOL = "Bash"
# Where Claude Code puts a Bash call's output after a zero exit status; any other status puts it under `error`.
OUTPUT_FIELDS = ("stdout", "stderr")
TEMPORARY_SUFFIX = ".tmp"
PYTEST_COMMAND = re.compile(r"\bpytest\b")
# pytest's last line once tests ran; a usage error, a wrong path, or a missing command ends without one.
PYTEST_SUMMARY = re.compile(r"\b\d+ (passed|failed|errors?)\b")
RETENTION_SECONDS = 7 * 24 * 60 * 60
STATE_DIRECTORY = Path("agent-harness/test-first")
DEFAULT_STATE_HOME = Path(".local/state")

NO_RUN = "Run the tests before changing production code: no pytest run in this session has seen the current tests."
TESTS_CHANGED = "Run the tests before changing production code: the tests changed after the last pytest run."
WAY_FORWARD = (
    " After writing a new test, run it and see it fail for the expected reason (Red) before implementing;"
    " before a refactoring, run the suite and see it pass (Green). Running only the related tests is enough,"
    " for example `python -m pytest tests/test_module.py`."
)


@dataclass(frozen=True, slots=True)
class Project:
    """A Git working tree whose Python tests decide whether its production code may change."""

    root: Path

    @classmethod
    def containing(cls, path: Path) -> Project | None:
        """The nearest enclosing directory with a `.git` entry, or None outside any repository."""
        return next((cls(directory) for directory in (path, *path.parents) if (directory / ".git").exists()), None)

    def tests(self) -> str:
        """A digest of every test file's path and content; empty when the project has none."""
        digest = hashlib.sha256()
        found = False
        for path in sorted(self._test_files()):
            found = True
            digest.update(str(path.relative_to(self.root)).encode() + b"\0")
            digest.update(_content_digest(path))
        return digest.hexdigest() if found else ""

    def _test_files(self) -> list[Path]:
        files = []
        for directory, subdirectories, names in os.walk(self.root):
            subdirectories[:] = [name for name in subdirectories if not _is_excluded(Path(directory, name))]
            files.extend(Path(directory, name) for name in names if is_test_file(name))
        return files


class Command(StrEnum):
    """What the hook was started for: judging an edit before it runs, or remembering a finished Bash call."""

    PRE = "pre"
    RECORD = "record"


def main(arguments: list[str]) -> int:
    """`pre` answers a PreToolUse payload from stdin; `record` remembers a PostToolUse Bash payload."""
    command = _command(arguments)
    if command is None:
        print(f"usage: guard_test_first.py <{'|'.join(Command)}>", file=sys.stderr)
        return 2
    return run(command, json.loads(sys.stdin.read() or "{}"))


def run(command: Command, payload: dict) -> int:
    """Carry out one hook command on its payload and return the hook exit status."""
    match command:
        case Command.PRE:
            return hook_decision.emit(decide(payload))
        case Command.RECORD:
            record(payload)
            return 0


def decide(payload: dict) -> Verdict:
    """Deny an edit of a Python module in a project with tests unless a pytest run has seen its current tests."""
    project = _held_project(payload)
    tests = project.tests() if project is not None else ""
    if project is None or not tests:
        return hook_decision.ALLOW
    seen = _seen_tests(_state_file(payload)).get(str(project.root))
    if seen == tests:
        return hook_decision.ALLOW
    return hook_decision.deny((NO_RUN if seen is None else TESTS_CHANGED) + WAY_FORWARD, "test run before change")


def record(payload: dict) -> None:
    """Remember the tests a pytest run that reported results saw, for the session and the project it ran in."""
    project = Project.containing(_cwd(payload)) if _ran_pytest(payload) else None
    if project is not None:
        _remember(_state_file(payload), project)


def _is_excluded(directory: Path) -> bool:
    return directory.name in EXCLUDED_DIRECTORIES or (directory / VIRTUAL_ENVIRONMENT_MARKER).exists()


def _content_digest(path: Path) -> bytes:
    """The digest of a file's content; a dangling link or unreadable file is empty, so it never fails the guard."""
    try:
        return hashlib.sha256(path.read_bytes()).digest()
    except OSError:
        return b""


def _ran_pytest(payload: dict) -> bool:
    """Whether a Bash call named pytest and printed the summary pytest prints once tests ran."""
    command = payload.get("tool_input", {}).get("command", "")
    is_pytest = payload.get("tool_name") == SHELL_TOOL and PYTEST_COMMAND.search(str(command)) is not None
    return is_pytest and PYTEST_SUMMARY.search(_output(payload)) is not None


def _remember(state: Path, project: Project) -> None:
    seen = _seen_tests(state) | {str(project.root): project.tests()}
    state.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # A unique name per writer, so two Bash calls that finish together never move each other's file.
    with tempfile.NamedTemporaryFile("w", dir=state.parent, suffix=TEMPORARY_SUFFIX, delete=False) as temporary:
        temporary.write(json.dumps(seen))
    Path(temporary.name).replace(state)
    _prune(state.parent)


def _command(arguments: list[str]) -> Command | None:
    try:
        return Command(arguments[0]) if len(arguments) == 1 else None
    except ValueError:
        return None


def is_test_file(name: str) -> bool:
    """Whether a file name is one pytest collects or configures tests from."""
    return any(fnmatch.fnmatch(name, pattern) for pattern in TEST_GLOBS)


def is_production_file(name: str) -> bool:
    """Whether a file name holds Python code other than tests."""
    return name.endswith(".py") and not is_test_file(name)


def _held_project(payload: dict) -> Project | None:
    """The project of the production file an edit tool targets; None for any other call."""
    target = _target(payload)
    if payload.get("tool_name") not in EDIT_TOOLS or target is None or not is_production_file(target.name):
        return None
    return Project.containing(target.parent)


def _target(payload: dict) -> Path | None:
    value = payload.get("tool_input", {}).get("file_path")
    # Resolved like the working directory a run is recorded under, so a link or `..` names the same project.
    return (_cwd(payload) / Path(value).expanduser()).resolve() if isinstance(value, str) and value else None


def _cwd(payload: dict) -> Path:
    value = payload.get("cwd")
    return Path(value).resolve() if isinstance(value, str) and value else Path.cwd()


def _output(payload: dict) -> str:
    """The text a Bash call printed."""
    response = payload.get("tool_response")
    parts = [response.get(key) for key in OUTPUT_FIELDS] if isinstance(response, dict) else [response]
    parts.append(payload.get("error"))
    return "\n".join(part for part in parts if isinstance(part, str))


def _state_file(payload: dict) -> Path:
    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / DEFAULT_STATE_HOME)
    session = hashlib.sha256(str(payload.get("session_id", "")).encode()).hexdigest()[:32]
    return base / STATE_DIRECTORY / f"{session}.json"


def _seen_tests(state: Path) -> dict[str, str]:
    try:
        value = json.loads(state.read_text())
    except OSError, ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _prune(directory: Path) -> None:
    cutoff = time.time() - RETENTION_SECONDS
    for path in directory.glob("*.json"):
        if _modified(path) < cutoff:
            path.unlink(missing_ok=True)


def _modified(path: Path) -> float:
    """When the file last changed; another session's prune may have removed it, which counts as now."""
    try:
        return path.stat().st_mtime
    except FileNotFoundError:
        return time.time()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
