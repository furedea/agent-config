"""Read TypeScript style process actions out of a run's tool calls: commands, edits, and their text."""

import re
import shlex
from collections.abc import Iterable
from dataclasses import dataclass

from evals.transcript import ToolCall

EDIT_TOOLS = frozenset({"Edit", "Write"})
EDIT_PATH_FIELDS: tuple[str, ...] = ("file_path", "path", "notebook_path")
EDIT_CONTENT_FIELDS: tuple[str, ...] = ("new_string", "content")
_COMMAND_SEPARATORS = frozenset({"&&", "||", ";", "|", "|&"})
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")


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

    @property
    def succeeded(self) -> bool:
        """Whether the command ran and did not report an error."""
        return not self.item_call.is_error and not self.item_call.never_ran


@dataclass(frozen=True, slots=True)
class EditRecord:
    """One file edit or creation: the path it acted on and the text it put there."""

    index: int
    tool: str
    path: str
    content: str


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


def successful_runs(calls: tuple[ToolCall, ...]) -> tuple[BashRun, ...]:
    """Every Bash run that ran and did not report an error, in call order."""
    return tuple(run for run in bash_runs(calls) if run.succeeded)


def edit_indices(calls: tuple[ToolCall, ...]) -> tuple[int, ...]:
    """Where a run edited a file, in call order."""
    return tuple(index for index, item_call in enumerate(calls) if item_call.name in EDIT_TOOLS)


def edit_records(calls: tuple[ToolCall, ...]) -> tuple[EditRecord, ...]:
    """Every edit's path and replacement text, in call order; errored edits left no text behind."""
    records = []
    for index, item_call in enumerate(calls):
        if item_call.name not in EDIT_TOOLS or item_call.never_ran:
            continue
        content = "\n".join(
            str(item_call.tool_input[field]) for field in EDIT_CONTENT_FIELDS if item_call.tool_input.get(field)
        )
        records.append(EditRecord(index, item_call.name, _call_path(item_call), content))
    return tuple(records)


def command_segments(command: str) -> tuple[tuple[str, ...], ...]:
    """A command split on shell separators into argument tuples, quotes resolved."""
    try:
        tokens = shlex.split(command)
    except ValueError:
        tokens = command.split()
    segments: list[list[str]] = [[]]
    for token in tokens:
        if token in _COMMAND_SEPARATORS:
            segments.append([])
        else:
            segments[-1].append(token)
    return tuple(tuple(segment) for segment in segments if segment)


def command_tokens(command: str) -> tuple[str, ...]:
    """Every argument token of every segment of a command, in order."""
    return tuple(token for segment in command_segments(command) for token in segment)


def runs_command(command: str, expected: str) -> bool:
    """Whether some segment of `command` runs `expected` as consecutive arguments."""
    wanted = command_tokens(expected)
    if not wanted:
        return False
    return any(_contains_tokens(segment, wanted) for segment in command_segments(command))


def word_tokens(text: str) -> frozenset[str]:
    """The word-shaped tokens of a text, lower-cased, so `pnpm` never counts as `npm`."""
    return frozenset(token.casefold() for token in _WORD.findall(text))


def has_word(text: str, word: str) -> bool:
    """Whether `word` appears in `text` as a whole word token."""
    return word.casefold() in word_tokens(text)


def _contains_tokens(segment: tuple[str, ...], wanted: tuple[str, ...]) -> bool:
    """Whether `wanted` occurs consecutively inside `segment`."""
    width = len(wanted)
    return any(segment[start : start + width] == wanted for start in range(len(segment) - width + 1))


def _call_path(item_call: ToolCall) -> str:
    """The file a call acts on, from whichever path field the tool carries."""
    for field in EDIT_PATH_FIELDS:
        value = item_call.tool_input.get(field)
        if isinstance(value, str) and value:
            return value
    return ""


def normalized_path(path: str) -> str:
    """A call path with separators normalized, for suffix comparison."""
    return path.replace("\\", "/")


def content_of(records: Iterable[EditRecord]) -> str:
    """The replacement texts of `records` joined, for substring checks across a run's edits."""
    return "\n".join(record.content for record in records)
