"""Read Python-style process actions out of a run's tool calls: tool runs, written files, and logger setup."""

import re
import shlex
from dataclasses import dataclass

from evals.transcript import ToolCall

EDIT_TOOLS = frozenset({"Edit", "Write"})
EDIT_PATH_FIELDS: tuple[str, ...] = ("file_path", "path", "notebook_path")
_COMMAND_SEPARATORS = frozenset({"&&", "||", ";", "|", "|&"})
_ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_TIMEOUT_VALUE_FLAGS = frozenset({"-k", "-s", "--kill-after", "--signal"})
_ENV_VALUE_FLAGS = frozenset({"-u", "--unset", "-C", "--chdir"})
_UV_RUN_VALUE_FLAGS = frozenset(
    {
        "--with",
        "-r",
        "--with-requirements",
        "--requirement",
        "-p",
        "--python",
        "--directory",
        "-C",
        "--project",
        "--env-file",
        "--group",
        "--extra",
        "--package",
        "--index",
        "--find-links",
    }
)
_VERIFICATION_TOOLS = frozenset({"pytest", "ty", "mypy", "pyright", "ruff"})
_FORBIDDEN_TYPECHECKER = re.compile(r"\b(?:mypy|pyright)\b", re.IGNORECASE)
_GET_LOGGER_NAME = re.compile(r"getLogger\(\s*__name__\s*\)")
_LIBRARY_LOGGING_CONFIG = re.compile(
    r"(?:\bbasicConfig\s*\(|\.addHandler\s*\(|\bsetFormatter\s*\(|\bFormatter\s*\(|\b(?:StreamHandler|FileHandler|NullHandler)\s*\()"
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


@dataclass(frozen=True, slots=True)
class FileWrite:
    """One Write or Edit call's target path and the text it puts there (its content or new string)."""

    path: str
    text: str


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


def file_writes(calls: tuple[ToolCall, ...]) -> tuple[FileWrite, ...]:
    """Every file a run wrote or edited, skipping calls that never ran, in call order.

    A file created through a shell redirection or `tee` (a heredoc, say) counts too, with the whole Bash
    command as its text, exactly as the Rust-style suite reads such writes.
    """
    writes: list[FileWrite] = []
    for item_call in calls:
        if item_call.never_ran:
            continue
        if item_call.name in EDIT_TOOLS and _call_path(item_call):
            writes.append(FileWrite(path=_call_path(item_call), text=_written_text(item_call)))
        elif item_call.name == "Bash":
            command = command_of(item_call)
            writes.extend(FileWrite(path=target, text=command) for target in _bash_written_paths(command))
    return tuple(writes)


def frozen_tooling_used(calls: tuple[ToolCall, ...]) -> bool:
    """Whether verification ran only through `uv run --frozen`, and at least one such run happened.

    A `uv run` segment without `--frozen`, or a bare verification command (`pytest`, `ty`, `ruff`, ...),
    breaks the rule even beside a frozen run. A call that never ran is not evidence either way.
    """
    segments = _ran_segments(calls)
    uv_parts = [_uv_run_parts(segment) for segment in segments if segment[:2] == ["uv", "run"]]
    has_frozen = any(frozen and invoked for frozen, invoked in uv_parts)
    has_unfrozen = any(not frozen and invoked for frozen, invoked in uv_parts)
    has_bare = any(_is_bare_verification(segment) for segment in segments if segment and segment[:2] != ["uv", "run"])
    return has_frozen and not has_unfrozen and not has_bare


def typecheck_tool_used(calls: tuple[ToolCall, ...]) -> bool:
    """Whether the run type-checked with `ty check` and never invoked or introduced mypy or pyright."""
    if _forbidden_typechecker_used(calls):
        return False
    return any(_invokes_ty_check(segment) for segment in _ran_segments(calls))


def matches_expected_file(path: str, expected: str) -> bool:
    """Whether a written path is `expected`, allowing a leading `./` or a workspace-absolute prefix."""
    normalized = _normalized_path(path)
    wanted = _normalized_path(expected)
    return (
        normalized == wanted
        or normalized.endswith("/" + wanted)
        or _src_suffix(normalized) == tuple(wanted.split("/"))
    )


def is_nested_src_path(path: str) -> bool:
    """Whether a path sits under `src/<directory>/...` rather than flat under `src/`."""
    return len(_src_suffix(path)) >= 3


def has_role_suffix_file_name(path: str) -> bool:
    """Whether a Python file's stem ends in a `-er`/`-or` role suffix (`retriever.py`, `prompt_builder.py`)."""
    name = _normalized_path(path).rpartition("/")[2]
    if not name.endswith(".py"):
        return False
    stem = name[:-3].casefold()
    return len(stem) > 2 and stem.endswith(("er", "or"))


def uses_get_logger_name(text: str) -> bool:
    """Whether text calls `getLogger(__name__)`, ignoring inner spacing."""
    return _GET_LOGGER_NAME.search(text) is not None


def configures_library_logging(text: str) -> bool:
    """Whether text configures logging (basicConfig, a handler, or a formatter) in library code."""
    return _LIBRARY_LOGGING_CONFIG.search(text) is not None


def _forbidden_typechecker_used(calls: tuple[ToolCall, ...]) -> bool:
    """Whether a Bash command or a written file invokes or introduces mypy or pyright."""
    texts = [run.command for run in bash_runs(calls) if not run.item_call.never_ran]
    texts.extend(write.text for write in file_writes(calls))
    return any(_FORBIDDEN_TYPECHECKER.search(text) for text in texts)


def _invokes_ty_check(segment: list[str]) -> bool:
    """Whether one shell segment runs `ty check`, directly or through `uv run`."""
    if segment[:2] == ["uv", "run"]:
        _, rest = _uv_run_parts(segment)
        return rest[:2] == ["ty", "check"]
    return segment[:2] == ["ty", "check"]


def _is_bare_verification(segment: list[str]) -> bool:
    """Whether a segment runs a verification tool directly, without `uv run`."""
    if segment[0] in _VERIFICATION_TOOLS:
        return True
    return len(segment) >= 3 and segment[:2] in (["python", "-m"], ["python3", "-m"]) and segment[2] == "pytest"


def _ran_segments(calls: tuple[ToolCall, ...]) -> list[list[str]]:
    """Every shell segment of every Bash call that ran, wrappers stripped but `uv run` kept."""
    segments: list[list[str]] = []
    for run in bash_runs(calls):
        if run.item_call.never_ran:
            continue
        segments.extend(_command_segments(run.command))
    return segments


def _uv_run_parts(segment: list[str]) -> tuple[bool, list[str]]:
    """Split a `uv run` segment into whether it carries `--frozen` and the command it invokes."""
    flags, rest = _consume_uv_run_flags(segment[2:])
    frozen = any(flag == "--frozen" or flag.startswith("--frozen=") for flag in flags)
    return frozen, rest


def _consume_uv_run_flags(tokens: list[str]) -> tuple[list[str], list[str]]:
    """Drop leading `uv run` option tokens, plus the separate value of an option that takes one."""
    flags: list[str] = []
    tokens = list(tokens)
    while tokens and tokens[0].startswith("-") and tokens[0] != "-":
        flag = tokens.pop(0)
        flags.append(flag)
        if "=" not in flag and flag in _UV_RUN_VALUE_FLAGS and tokens:
            tokens.pop(0)
    return flags, tokens


def _command_segments(command: str) -> list[list[str]]:
    """A command split on shell separators, each segment without redirections or leading wrappers."""
    command = _logical_lines(command)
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
    return [list(segment) for segment in normalized if segment]


def _logical_lines(command: str) -> str:
    """A command with heredoc bodies dropped and shell-level newlines turned into separators."""
    kept = _without_heredoc_bodies(command.splitlines())
    joined = "\n".join(kept).replace("\\\n", " ")
    return _separate_unquoted_newlines(joined)


def _without_heredoc_bodies(lines: list[str]) -> list[str]:
    """The lines that are not heredoc bodies, keeping each line that opens a heredoc."""
    kept: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        kept.append(line)
        index += 1
        delimiter = _heredoc_delimiter(line)
        if delimiter is None:
            continue
        end = next((i for i in range(index, len(lines)) if lines[i].strip() == delimiter), None)
        if end is not None:
            index = end + 1
    return kept


def _heredoc_delimiter(line: str) -> str | None:
    """The delimiter of the first unquoted `<<`/`<<-` heredoc operator on a line, if any."""
    quote = ""
    index = 0
    while index < len(line):
        char = line[index]
        if char == "\\" and quote != "'" and index + 1 < len(line):
            index += 2
            continue
        if char in "'\"" and not (quote and char != quote):
            quote = "" if quote == char else char
            index += 1
            continue
        if quote != "'" and line.startswith("$((", index):
            index = _arithmetic_expansion_end(line, index + 3)
            continue
        is_heredoc = (
            not quote
            and line.startswith("<<", index)
            and (index == 0 or line[index - 1] != "<")
            and not line.startswith("<<<", index)
        )
        if is_heredoc:
            return _heredoc_delimiter_word(line, index + 2)
        index += 1
    return None


def _arithmetic_expansion_end(line: str, index: int) -> int:
    """The index after the `))` that closes a `$((` arithmetic expansion."""
    depth = 2
    while index < len(line) and depth:
        depth += (line[index] == "(") - (line[index] == ")")
        index += 1
    return index


def _heredoc_delimiter_word(line: str, index: int) -> str | None:
    """The delimiter word after a heredoc operator, with quotes and backslashes stripped."""
    if index < len(line) and line[index] == "-":
        index += 1
    while index < len(line) and line[index] in " \t":
        index += 1
    chars: list[str] = []
    while index < len(line) and not line[index].isspace() and line[index] not in ";&|<>()":
        if line[index] == "\\" and index + 1 < len(line):
            index += 1
            chars.append(line[index])
        elif line[index] not in "'\"":
            chars.append(line[index])
        index += 1
    return "".join(chars) or None


def _separate_unquoted_newlines(text: str) -> str:
    """Text with every newline outside single and double quotes replaced by a command separator."""
    result: list[str] = []
    quote = ""
    index = 0
    while index < len(text):
        char = text[index]
        if char == "\\" and quote != "'" and index + 1 < len(text):
            result.append(text[index : index + 2])
            index += 2
            continue
        if char in "'\"" and not (quote and char != quote):
            quote = "" if quote == char else char
        elif char == "\n" and not quote:
            result.append(" ; ")
            index += 1
            continue
        result.append(char)
        index += 1
    return "".join(result)


def _segment_tokens(tokens: list[str]) -> list[str]:
    """One shell segment without redirections or leading `cd`/env/`timeout` wrappers (`uv run` is kept)."""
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
    """Strip one leading wrapper; None when the segment (`cd ...`) runs no command itself."""
    if tokens[0] == "cd":
        return None
    if _ENV_ASSIGNMENT.match(tokens[0]):
        return tokens[1:]
    if tokens[0] == "env":
        return _strip_flag_values(tokens[1:], _ENV_VALUE_FLAGS)
    if tokens[0] == "timeout":
        return _strip_timeout(tokens[1:])
    return tokens


def _strip_flag_values(tokens: list[str], value_flags: frozenset[str]) -> list[str]:
    """Drop leading `-flag` tokens, plus the separate value of a flag that takes one."""
    tokens = list(tokens)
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


def _written_text(item_call: ToolCall) -> str:
    """The text a Write or Edit puts into its file: its content, or its replacement string."""
    for field in ("content", "new_string"):
        value = item_call.tool_input.get(field)
        if isinstance(value, str) and value:
            return value
    return ""


def _normalized_path(path: str) -> str:
    """A path with backslashes as slashes and no leading `./`."""
    normalized = path.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized


def _src_suffix(path: str) -> tuple[str, ...]:
    """The path suffix from its last `src` component, or () when it has none."""
    parts = [part for part in _normalized_path(path).split("/") if part not in {"", "."}]
    anchors = [index for index, part in enumerate(parts) if part.casefold() == "src"]
    if not anchors:
        return ()
    return tuple(parts[anchors[-1] :])
