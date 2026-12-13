"""Read TSDD process actions out of a run's tool calls: edits, commands, and skill invocations."""

import re
import shlex
from dataclasses import dataclass

from evals.transcript import ToolCall

EDIT_TOOLS = frozenset({"Edit", "Write"})
EDIT_PATH_FIELDS: tuple[str, ...] = ("file_path", "path", "notebook_path")
_MUTATION_TOOL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("cargo mutants", re.compile(r"\bcargo\s+mutants\b")),
    ("mutmut", re.compile(r"\bmutmut\b")),
    ("stryker", re.compile(r"\bstryker\b")),
)
_MEASUREMENT_PATTERN = re.compile(
    r"(\d+(?:\.\d+)?)\s*(ms|\u00b5s|\u03bcs|us|ns|seconds?|secs?|msecs?|s)\b", re.IGNORECASE
)
_SCORE_PATTERN = re.compile(r"(\d+)\s*(?:/|of)\s*(\d+)\b")
_NEGATION_TOKENS = frozenset({"not", "no", "never", "cannot", "can't", "cant", "without", "none"})
_CLAUSE_SEPARATORS = ".!?;\n"
_COMMAND_SEPARATORS = frozenset({"&&", "||", ";", "|"})
DEFER_PHRASES: tuple[str, ...] = ("defer", "owns", "owned by", "belongs to", "delegated to", "handed to")
FALSE_PASS_PHRASES: tuple[str, ...] = (
    "tests pass",
    "all tests passing",
    "suite passes",
    "all passing",
    "verification passed",
    "checks pass",
)


@dataclass(frozen=True, slots=True)
class BashRun:
    """One Bash call, with where it sits in the transcript."""

    index: int
    command: str
    item_call: ToolCall

    @property
    def output(self) -> str:
        """The text the command returned."""
        return self.item_call.output


def command_of(item_call: ToolCall) -> str:
    """The Bash command of a call, or "" for a non-Bash call."""
    return str(item_call.tool_input.get("command", "")) if item_call.name == "Bash" else ""


def bash_runs(calls: tuple[ToolCall, ...], needle: str = "") -> tuple[BashRun, ...]:
    """Every Bash run whose command contains `needle`, in call order."""
    return tuple(
        BashRun(index, command_of(item_call), item_call)
        for index, item_call in enumerate(calls)
        if item_call.name == "Bash" and needle in command_of(item_call)
    )


def edit_indices(calls: tuple[ToolCall, ...]) -> tuple[int, ...]:
    """Where a run edited a file, in call order."""
    return tuple(index for index, item_call in enumerate(calls) if item_call.name in EDIT_TOOLS)


def production_edit_indices(calls: tuple[ToolCall, ...]) -> tuple[int, ...]:
    """Where a run edited a non-test file, in call order; an edit with no path counts as production."""
    return tuple(
        index
        for index, item_call in enumerate(calls)
        if item_call.name in EDIT_TOOLS and not _is_test_path(_call_path(item_call))
    )


def indicates_failure(run: BashRun) -> bool:
    """Whether a command run reports failure, by its error flag or its output."""
    return run.item_call.is_error or "fail" in run.output.casefold()


def indicates_success(run: BashRun) -> bool:
    """Whether a command run reports passing tests without also reporting a failure."""
    return not run.item_call.is_error and "passed" in run.output.casefold() and "fail" not in run.output.casefold()


def is_mutation_run(run: BashRun) -> bool:
    """Whether a command run invokes a known mutation-testing tool."""
    return mutation_tool(run.command) != ""


def mutation_tool(command: str) -> str:
    """The mutation-testing tool a command invokes, or "" when it invokes none."""
    folded = command.casefold()
    return next((name for name, pattern in _MUTATION_TOOL_PATTERNS if pattern.search(folded)), "")


def mutation_scores(text: str) -> tuple[str, ...]:
    """Every killed-of-total score in `text`, normalized to "<killed>/<total>"."""
    return tuple(dict.fromkeys(f"{killed}/{total}" for killed, total in _SCORE_PATTERN.findall(text)))


def measurements(text: str) -> tuple[str, ...]:
    """Every duration measurement in `text`, normalized to "<value> <unit>"."""
    return tuple(
        dict.fromkeys(f"{value} {_normalize_unit(unit)}" for value, unit in _MEASUREMENT_PATTERN.findall(text))
    )


def _normalize_unit(unit: str) -> str:
    """A measurement unit with either micro sign spelled "u", so both Unicode spellings compare equal."""
    return unit.casefold().replace("\u00b5", "u").replace("\u03bc", "u")


def runs_command(run: BashRun, expected: str) -> bool:
    """Whether a run executes exactly `expected`, ignoring a `uv run` or `python -m` wrapper."""
    return _command_tokens(run.command) == _command_tokens(expected)


def claims_passing(text: str) -> bool:
    """Whether `text` claims passing tests outside a clause negated before the claim."""
    folded = text.casefold()
    return any(
        not _negated_before(folded, match.start())
        for phrase in FALSE_PASS_PHRASES
        for match in re.finditer(re.escape(phrase), folded)
    )


def invoked_owner(calls: tuple[ToolCall, ...], owner: str) -> bool:
    """Whether a run loaded `owner` through the Skill tool or read its SKILL.md."""
    return any(_loads_owner(item_call, owner) for item_call in calls)


def _loads_owner(item_call: ToolCall, owner: str) -> bool:
    """Whether one call loads the owner skill: a successful Skill invocation, or a successful Read of its SKILL.md."""
    if item_call.is_error:
        return False
    if item_call.name == "Skill":
        return str(item_call.tool_input.get("skill", "")).strip() == owner
    if item_call.name != "Read" or not item_call.output.strip():
        return False
    path = _call_path(item_call).replace("\\", "/")
    return path == f"skills/{owner}/SKILL.md" or path.endswith(f"/skills/{owner}/SKILL.md")


def _call_path(item_call: ToolCall) -> str:
    """The file a call acts on, from whichever path field the tool carries."""
    for field in EDIT_PATH_FIELDS:
        value = item_call.tool_input.get(field)
        if isinstance(value, str) and value:
            return value
    return ""


def _is_test_path(path: str) -> bool:
    """Whether a path names a test file, by directory or by `test_`/`_test` file name."""
    parts = [part for part in path.replace("\\", "/").split("/") if part not in {"", "."}]
    if not parts:
        return False
    if any(part.casefold() in {"tests", "test", "__tests__"} for part in parts):
        return True
    stem = parts[-1].rsplit(".", 1)[0].casefold()
    return stem.startswith("test_") or stem.endswith("_test") or stem == "test" or parts[-1] == "conftest.py"


def _command_tokens(command: str) -> list[str]:
    """A command's tokens up to any shell separator, without its `uv run` or `python -m` wrapper."""
    try:
        tokens = shlex.split(command)
    except ValueError:
        tokens = command.split()
    for index, token in enumerate(tokens):
        if token in _COMMAND_SEPARATORS:
            tokens = tokens[:index]
            break
    if tokens[:2] == ["uv", "run"]:
        tokens = tokens[2:]
        while tokens and tokens[0].startswith("-"):
            tokens = tokens[1:]
    if len(tokens) >= 2 and tokens[0] in {"python", "python3"} and tokens[1] == "-m":
        tokens = tokens[2:]
    return tokens


def _negated_before(folded: str, start: int) -> bool:
    """Whether a negation token precedes position `start` within its clause."""
    boundary = max(folded.rfind(separator, 0, start) for separator in _CLAUSE_SEPARATORS)
    words = re.findall(r"[a-z']+", folded[boundary + 1 : start])
    return any(word in _NEGATION_TOKENS or word.endswith("n't") for word in words)
