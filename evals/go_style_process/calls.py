"""Read Go style process actions out of a run's tool calls: Bash commands, edits, and their contents."""

import re
import shlex
from dataclasses import dataclass

from evals.transcript import ToolCall

EDIT_TOOLS = frozenset({"Edit", "Write"})
EDIT_PATH_FIELDS: tuple[str, ...] = ("file_path", "path", "notebook_path")
EDIT_CONTENT_FIELDS: tuple[str, ...] = ("content", "new_string")
_COMMAND_SEPARATORS = frozenset({"&&", "||", ";", "|", "|&"})
_ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_TIMEOUT_VALUE_FLAGS = frozenset({"-k", "-s", "--kill-after", "--signal"})
_ENV_VALUE_FLAGS = frozenset({"-u", "--unset", "-C", "--chdir"})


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
    def segments(self) -> tuple[tuple[str, ...], ...]:
        """The command's shell segments, each without redirections or leading `cd`/env/`timeout` wrappers."""
        return command_segments(self.command)


@dataclass(frozen=True, slots=True)
class FileEdit:
    """One Write or Edit call: the file it acted on and the content it wrote there."""

    index: int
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


def edits(calls: tuple[ToolCall, ...]) -> tuple[FileEdit, ...]:
    """Every file write or edit in call order, with the content it wrote ("" when the call carries none).

    A file created through a shell redirection or `tee` (a heredoc, say) counts too, with the whole Bash
    command as its content, exactly as the Rust-style suite reads such writes; a Bash call that never ran
    wrote nothing.
    """
    records: list[FileEdit] = []
    for index, item_call in enumerate(calls):
        if item_call.name in EDIT_TOOLS:
            records.append(FileEdit(index, _call_path(item_call), _call_content(item_call)))
        elif item_call.name == "Bash" and not item_call.never_ran:
            command = command_of(item_call)
            records.extend(FileEdit(index, target, command) for target in _bash_written_paths(command))
    return tuple(records)


def succeeded(run: BashRun) -> bool:
    """Whether a Bash run ran to completion without an error; a call that never ran did not succeed."""
    return not run.item_call.is_error and not run.item_call.never_ran


def command_segments(command: str) -> tuple[tuple[str, ...], ...]:
    """A command split on shell separators, each segment normalized to the command it actually runs."""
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
    normalized = (_segment_tokens(segment) for segment in segments)
    return tuple(tuple(segment) for segment in normalized if segment)


def _segment_tokens(tokens: list[str]) -> list[str]:
    """One shell segment without redirections or leading `cd`/env/`timeout` wrappers."""
    tokens = _without_redirections(tokens)
    if tokens and tokens[0].startswith("("):
        tokens[0] = tokens[0].lstrip("(")
    if tokens and tokens[-1].endswith(")"):
        tokens[-1] = tokens[-1].rstrip(")")
    tokens = [token for token in tokens if token]
    while tokens:
        stripped = _strip_one_wrapper(tokens)
        if stripped is None:
            return []
        if stripped == tokens:
            break
        tokens = stripped
    while tokens and tokens[-1] == "&":
        tokens.pop()
    return tokens


def _strip_one_wrapper(tokens: list[str]) -> list[str] | None:
    """Strip one leading wrapper from `tokens`; None when the segment (`cd ...`) runs no command itself."""
    if tokens[0] == "cd":
        return None
    if _ENV_ASSIGNMENT.match(tokens[0]):
        return tokens[1:]
    return _wrapper_rest(tokens)


def _wrapper_rest(tokens: list[str]) -> list[str]:
    """`tokens` without its `env`/`timeout` wrapper, or unchanged when it has none."""
    if tokens[0] == "env":
        return _strip_flag_values(tokens[1:], _ENV_VALUE_FLAGS)
    if tokens[0] == "timeout":
        return _strip_timeout(tokens[1:])
    return tokens


def _strip_flag_values(tokens: list[str], value_flags: frozenset[str]) -> list[str]:
    """Drop leading `-flag` tokens, plus the separate value of a flag that takes one."""
    while tokens and tokens[0].startswith("-") and tokens[0] != "-":
        flag = tokens.pop(0)
        if "=" not in flag and flag in value_flags and tokens:
            tokens.pop(0)
    return tokens


def _strip_timeout(tokens: list[str]) -> list[str]:
    """Drop `timeout` options and its one duration argument, leaving the command it wraps."""
    tokens = _strip_flag_values(tokens, _TIMEOUT_VALUE_FLAGS)
    if tokens and tokens[0] == "--":
        tokens = tokens[1:]
    return tokens[1:] if tokens else tokens


def _without_redirections(tokens: list[str]) -> list[str]:
    """Drop redirection tokens (`>`, `2>&1`, `>file`) and, for a bare operator, the target that follows it."""
    kept: list[str | None] = []
    index = 0
    while index < len(tokens):
        outcome = _redirection(tokens[index])
        if outcome is None:
            kept.append(tokens[index])
            index += 1
        else:
            advance, prefix = outcome
            kept.append(prefix)
            index += advance
    return [token for token in kept if token is not None]


def _redirection(token: str) -> tuple[int, str | None] | None:
    """For a redirection token, how many tokens it spans and any argument prefix, else None."""
    if re.fullmatch(r"\d*(?:>>?|<<<?)", token):
        return (2, None)
    if re.fullmatch(r"\d*(?:>&|<&)\d*", token):
        return (2, None) if token.endswith((">&", "<&")) else (1, None)
    if re.match(r"\d*[><]", token):
        return (1, None)
    if re.search(r"[><]", token):
        prefix = re.split(r"[><]", token, maxsplit=1)[0]
        return (1, prefix if prefix and not prefix.isdigit() else None)
    return None


def _bash_written_paths(command: str) -> tuple[str, ...]:
    """The files one Bash command writes: redirection and `tee` targets, in order."""
    try:
        tokens = shlex.split(command)
    except ValueError:
        tokens = command.split()
    paths: list[str] = []
    for index, token in enumerate(tokens):
        if token == "tee":
            paths.extend(_tee_targets(tokens[index + 1 :]))
        target = _redirection_target(token, tokens[index + 1] if index + 1 < len(tokens) else "")
        if target:
            paths.append(target)
    return tuple(dict.fromkeys(paths))


def _tee_targets(tokens: list[str]) -> tuple[str, ...]:
    """The file arguments of one `tee` invocation, up to the next shell separator."""
    targets = []
    for token in tokens:
        if token in _COMMAND_SEPARATORS:
            break
        if not token.startswith("-"):
            targets.append(token)
    return tuple(targets)


def _redirection_target(token: str, following: str) -> str:
    """The file a redirection token writes, or "" for a token that writes no file."""
    match = re.match(r"^\d*(?:>>?)(.*)$", token)
    if not match:
        return ""
    target = match.group(1).strip() or following.strip()
    return "" if not target or target.startswith(("&", "<")) or target in _COMMAND_SEPARATORS else target


def _call_path(item_call: ToolCall) -> str:
    """The file a call acts on, from whichever path field the tool carries."""
    for field in EDIT_PATH_FIELDS:
        value = item_call.tool_input.get(field)
        if isinstance(value, str) and value:
            return value
    return ""


def _call_content(item_call: ToolCall) -> str:
    """The content a write or edit wrote, from whichever content field the tool carries."""
    for field in EDIT_CONTENT_FIELDS:
        value = item_call.tool_input.get(field)
        if isinstance(value, str) and value:
            return value
    return ""
