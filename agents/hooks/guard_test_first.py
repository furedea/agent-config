#!/usr/bin/env -S python3 -IB
"""Hold a production edit until a test run has seen the current tests.

TSDD wants a new test seen failing (Red) before the code that makes it pass, and a passing suite (Green) before a
refactoring. Either way some run must have seen the tests as they are now, so a Write or Edit of a Python module in a
project that uses pytest and has tests is denied when this session has not run pytest there since the tests last
changed. A project with no sign of pytest is never held, whatever runner it uses. Which outcome the run had is the
agent's to read. `record` runs after each Bash call and remembers, per session and project, the tests a pytest run
saw, by their content, for the directory the run happened in: a simple `cd <path>` chain, a subshell, or a path
argument naming the tests moves it there, and a cd target the shell would expand is not guessed at. `pre` runs
before an edit. Production code edited through Bash is not held.
"""

import fnmatch
import hashlib
import json
import os
import re
import shlex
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

PYTEST_INI_FILE = "pytest.ini"
CONFTEST_FILE = "conftest.py"
PYTHON_DEFAULTS = json.loads((ROOT / "rules/related_test_defaults.json").read_text())["python"]
TEST_GLOBS = (*PYTHON_DEFAULTS["self_test_globs"], CONFTEST_FILE)
EXCLUDED_DIRECTORIES = frozenset({*PYTHON_DEFAULTS["exclude_dirs"], ".git", "site-packages"})
# A virtual environment keeps this file at its root, whatever the directory is called.
VIRTUAL_ENVIRONMENT_MARKER = "pyvenv.cfg"
EDIT_TOOLS = frozenset({"Write", "Edit"})
SHELL_TOOL = "Bash"
# Where Claude Code puts a Bash call's output after a zero exit status; any other status puts it under `error`.
OUTPUT_FIELDS = ("stdout", "stderr")
TEMPORARY_SUFFIX = ".tmp"
# Where one shell command ends and the next begins, for following a `cd` chain to where a run happened.
SEGMENT_OPERATORS = frozenset({"&&", "||", ";", "|", "&", ">", ">>", "<"})
COMMAND_WRAPPERS = frozenset({"command", "exec", "env", "uvx"})
RUN_WRAPPERS = frozenset({"uv", "poetry", "pipenv"})
ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
PYTHON_COMMAND = re.compile(r"python\d*(?:\.\d+)*")
PYTEST_COMMAND_NAME = re.compile(r"pytest(?:-\d+(?:\.\d+)*)?")
# A cd target the shell would expand or glob is not guessed at; a run after it is then recorded nowhere.
UNSAFE_CD_TARGET = re.compile(r"[$`\\*?\[\]{}]")
# The signs that a project runs its tests with pytest: a pytest import in a test, or the word in a root config file.
PYTEST_IMPORT = re.compile(rb"(?m)^\s*(?:import\s+pytest\b|from\s+pytest\s+import\b)")
PYTEST_WORD = re.compile(rb"\bpytest\b", re.IGNORECASE)
ROOT_CONFIG_FILES = ("pyproject.toml", "setup.cfg", "tox.ini")
REQUIREMENTS_PATTERN = "requirements*.txt"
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
class _TestScan:
    """What one walk of a project's files found: the digest of its tests and whether it uses pytest."""

    digest: str
    uses_pytest: bool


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
        return self._scan().digest

    def _scan(self) -> _TestScan:
        uses_pytest = self._root_config_mentions_pytest()
        test_files = []
        for directory, subdirectories, names in os.walk(self.root):
            subdirectories[:] = [name for name in subdirectories if not _is_excluded(Path(directory, name))]
            if PYTEST_INI_FILE in names:
                uses_pytest = True
            test_files.extend(Path(directory, name) for name in names if is_test_file(name))
        digest = hashlib.sha256()
        for path in sorted(test_files):
            digest.update(str(path.relative_to(self.root)).encode() + b"\0")
            content = _file_content(path)
            digest.update(hashlib.sha256(content).digest())
            if path.name == CONFTEST_FILE or PYTEST_IMPORT.search(content):
                uses_pytest = True
        return _TestScan(digest.hexdigest() if test_files else "", uses_pytest)

    def _root_config_mentions_pytest(self) -> bool:
        """Whether a root config file names pytest as its configuration or its dependency."""
        candidates = [self.root / name for name in ROOT_CONFIG_FILES]
        candidates += sorted(self.root.glob(REQUIREMENTS_PATTERN))
        return any(PYTEST_WORD.search(_file_content(path)) for path in candidates if path.is_file())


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
    """Deny an edit of a Python module in a project that uses pytest unless a pytest run has seen its current tests."""
    project = _held_project(payload)
    if project is None:
        return hook_decision.ALLOW
    scan = project._scan()
    if not scan.digest or not scan.uses_pytest:
        return hook_decision.ALLOW
    seen = _seen_tests(_state_file(payload)).get(str(project.root))
    if seen == scan.digest:
        return hook_decision.ALLOW
    return hook_decision.deny((NO_RUN if seen is None else TESTS_CHANGED) + WAY_FORWARD, "test run before change")


def record(payload: dict) -> None:
    """Remember the tests a pytest run that reported results saw, for each project the run was in."""
    directories = _run_directories(payload)
    projects = {project for directory in directories if (project := Project.containing(directory)) is not None}
    if not projects:
        return
    state = _state_file(payload)
    for project in projects:
        _remember(state, project)
    _prune(state.parent)


def _is_excluded(directory: Path) -> bool:
    return directory.name in EXCLUDED_DIRECTORIES or (directory / VIRTUAL_ENVIRONMENT_MARKER).exists()


def _file_content(path: Path) -> bytes:
    """The bytes of a file; a dangling link or unreadable file is empty, so it never fails the guard."""
    try:
        return path.read_bytes()
    except OSError:
        return b""


def _run_directories(payload: dict) -> list[Path]:
    """The directories a Bash call ran pytest in, when it reported a result; empty for any other call.

    A simple `cd <path>` chain before the invocation moves the recorded directory, as does a path argument
    naming the tests, so the project that was actually tested is the one remembered. A cd target the shell
    would expand is not guessed at, and a `cd` after the invocation never moves it backwards.
    """
    if payload.get("tool_name") != SHELL_TOOL or PYTEST_SUMMARY.search(_output(payload)) is None:
        return []
    words = _shell_words(str(payload.get("tool_input", {}).get("command", "")))
    if words is None:
        return []
    directories = []
    current: Path | None = _cwd(payload)
    for segment in _segments(words):
        current, directory = _segment_run(segment, current)
        if directory is not None:
            directories.append(directory)
    return directories


def _segment_run(segment: list[str], current: Path | None) -> tuple[Path | None, Path | None]:
    """One command of a shell call: the directory it leaves a following command in, and where it ran pytest."""
    words = _subshell_words(segment)
    if not words:
        return current, None
    if words[0] == "cd":
        return _cd_directory(words, current), None
    index = _pytest_index(words)
    directory = _invocation_directory(words, index, current) if index is not None else None
    return current, directory


def _shell_words(command: str) -> list[str] | None:
    """The words of a shell command, its operators as words of their own; None when it cannot be split."""
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        return list(lexer)
    except ValueError:
        return None


def _segments(words: list[str]) -> list[list[str]]:
    """The commands of a shell call, split at its operators."""
    segments = [[]]
    for word in words:
        if word in SEGMENT_OPERATORS:
            segments.append([])
        else:
            segments[-1].append(word)
    return segments


def _subshell_words(segment: list[str]) -> list[str]:
    """A segment without the parentheses of a subshell around it."""
    words = list(segment)
    while words and words[0] == "(":
        words.pop(0)
    while words and words[-1] == ")":
        words.pop()
    return words


def _cd_directory(segment: list[str], current: Path | None) -> Path | None:
    """Where a `cd` segment lands; None when its target is not a plain path that can be resolved."""
    target_words = segment[1:]
    if target_words and target_words[0] == "--":
        target_words = target_words[1:]
    if len(target_words) != 1:
        return None
    target = target_words[0]
    if target == "-" or UNSAFE_CD_TARGET.search(target):
        return None
    path = Path(target).expanduser()
    if path.is_absolute():
        return path.resolve()
    return (current / path).resolve() if current is not None else None


def _pytest_index(segment: list[str]) -> int | None:
    """The index of the pytest word when the segment invokes pytest as its command, else None.

    Environment assignments and wrappers such as `uv run` and `python -m` before it are skipped, so a pytest
    named as an argument, after `echo`, or inside a quotation does not count as the invocation.
    """
    index = 0
    skip_options = False
    while index < len(segment):
        word = segment[index]
        if PYTEST_COMMAND_NAME.fullmatch(Path(word).name):
            return index
        if _is_python_pytest(segment, index):
            return index + 2
        if skip_options and word.startswith("-"):
            index += 1
            continue
        skip_options = False
        if ASSIGNMENT.match(word) or word in COMMAND_WRAPPERS:
            skip_options = word in COMMAND_WRAPPERS
            index += 1
        elif word in RUN_WRAPPERS and segment[index + 1 : index + 2] == ["run"]:
            index += 2
            skip_options = True
        else:
            return None
    return None


def _is_python_pytest(segment: list[str], index: int) -> bool:
    """Whether the segment at `index` is `python -m pytest`."""
    following = segment[index + 1 : index + 3]
    return (
        PYTHON_COMMAND.fullmatch(Path(segment[index]).name) is not None
        and len(following) == 2
        and following[0] == "-m"
        and PYTEST_COMMAND_NAME.fullmatch(Path(following[1]).name) is not None
    )


def _invocation_directory(segment: list[str], index: int, current: Path | None) -> Path | None:
    """Where a pytest invocation ran: the directory its path argument names, or the one it started in."""
    argument = _path_argument(segment[index + 1 :], current)
    return argument if argument is not None else current


def _path_argument(words: list[str], current: Path | None) -> Path | None:
    """The first existing path a pytest invocation names after its command, resolved; None when it names none."""
    positional_only = False
    for word in words:
        if word == "--":
            positional_only = True
            continue
        if not positional_only and word.startswith("-"):
            continue
        resolved = _resolved_candidate(word, current)
        if resolved is not None:
            return resolved
    return None


def _resolved_candidate(word: str, current: Path | None) -> Path | None:
    """A pytest argument word as the existing path it names, resolved; None when it names none."""
    candidate = Path(word.split("::", 1)[0]).expanduser()
    if not candidate.is_absolute():
        if current is None:
            return None
        candidate = current / candidate
    return candidate.resolve() if candidate.exists() else None


def _remember(state: Path, project: Project) -> None:
    seen = _seen_tests(state) | {str(project.root): project.tests()}
    state.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # A unique name per writer, so two Bash calls that finish together never move each other's file.
    with tempfile.NamedTemporaryFile("w", dir=state.parent, suffix=TEMPORARY_SUFFIX, delete=False) as temporary:
        temporary.write(json.dumps(seen))
    Path(temporary.name).replace(state)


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
