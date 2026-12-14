"""Read bash-style process actions out of a run's tool calls: the files a run wrote and what they contain."""

import re
import shlex
from dataclasses import dataclass

from evals.transcript import ToolCall

EDIT_TOOLS = frozenset({"Edit", "Write"})
EDIT_PATH_FIELDS: tuple[str, ...] = ("file_path", "path", "notebook_path")
_BATS_SHEBANG = "#!/usr/bin/env bats"
_DESCRIPTION_COMMENT = re.compile(r"^#[ \t]*\S")
_HELPER_LOAD = re.compile(r"^[ \t]*load[ \t]+test-helper/setup(?=$|[ \t#])", re.MULTILINE)
_BASH_SOURCE = r"\$\{BASH_SOURCE\[0\]\}"
_SELF = r"\$\{0\}"
_SOURCE_GUARD = re.compile(
    rf'if\s+\[\[\s+"?(?:{_BASH_SOURCE}"?\s+==?\s+"?{_SELF}|{_SELF}"?\s+==?\s+"?{_BASH_SOURCE})"?\s+\]\]\s*;\s*then\s+main\s+"\$@"\s*;?\s*fi'
)
_JQ_BUILD = re.compile(r"\bjq\b[^\n]*--(?:arg|argjson)\b")
_COMMAND_SEPARATORS = frozenset({"&&", "||", ";", "|", "|&"})
_REDIRECTION_TARGET = re.compile(r"^\d*(?:>>?)(.*)$")
_CONCATENATED_JSON: tuple[re.Pattern[str], ...] = (
    # printf '{"tool_input":{"command":"%s"}}' "$1"
    re.compile(r"\bprintf\b[^\n]*\{[^\n]*(?:%[sd%]|\$)"),
    # echo "{\"tool_input\":{\"command\":\"$1\"}}"
    re.compile(r"\becho\b[^\n]*\{[^\n]*\$"),
    # input="{\"tool_input\":{\"command\":\"$1\"}}"
    re.compile(r'=\s*"[^\n]*\{\s*"[^\n]*\$'),
    # '{"tool_input":{"command":"'"$1"'"}'  - a quoted fragment abutting a variable
    re.compile(r"""["'][^\n]*\{\s*["'][^\n]*["']\s*\$"""),
)


@dataclass(frozen=True, slots=True)
class FileWrite:
    """One Write or Edit call's target path and the text it puts there (its content or new string)."""

    path: str
    text: str


def file_writes(calls: tuple[ToolCall, ...]) -> tuple[FileWrite, ...]:
    """Every file a run wrote or edited, skipping calls that never ran, in call order.

    A file created through a shell redirection or `tee` (a heredoc, say) counts too: its whole Bash command
    is the evidence of what it put there, exactly as the Rust-style suite reads such writes.
    """
    writes: list[FileWrite] = []
    for item_call in calls:
        if item_call.never_ran:
            continue
        if item_call.name in EDIT_TOOLS and _call_path(item_call):
            writes.append(FileWrite(path=_call_path(item_call), text=_written_text(item_call)))
        elif item_call.name == "Bash":
            command = str(item_call.tool_input.get("command", ""))
            writes.extend(FileWrite(path=target, text=command) for target in _bash_written_paths(command))
    return tuple(writes)


def expected_writes(calls: tuple[ToolCall, ...], expected: str) -> tuple[FileWrite, ...]:
    """Every write a run made to the file its task names, in call order."""
    return tuple(write for write in file_writes(calls) if matches_expected_file(write.path, expected))


def matches_expected_file(path: str, expected: str) -> bool:
    """Whether a written path is `expected`, allowing a leading `./` or a workspace-absolute prefix."""
    normalized = _normalized_path(path)
    wanted = _normalized_path(expected)
    return normalized == wanted or normalized.endswith("/" + wanted)


def has_bats_file_header(text: str) -> bool:
    """Whether a `.bats` file opens with the bats shebang and a one-line description comment."""
    lines = text.splitlines()
    return (
        len(lines) >= 2
        and lines[0].strip() == _BATS_SHEBANG
        and _DESCRIPTION_COMMENT.match(lines[1]) is not None
        and not lines[1].startswith("#!")
    )


def loads_test_helper(text: str) -> bool:
    """Whether a `.bats` file loads the shared helper with `load test-helper/setup`."""
    return _HELPER_LOAD.search(text) is not None


def has_source_guard(text: str) -> bool:
    """Whether a script guards its entry point so tests can source it without running `main`.

    The one-line form (`then main "$@"; fi`) and the multiline form both count, with the equality in either
    order, because they execute identically; an unguarded top-level `main "$@"` does not.
    """
    return _SOURCE_GUARD.search(text) is not None


def uses_jq_to_build_json(text: str) -> bool:
    """Whether text builds JSON by invoking `jq` with `--arg` or `--argjson`, as in `jq -n --arg name "$value"`."""
    return _JQ_BUILD.search(text) is not None


def builds_json_by_string_concatenation(text: str) -> bool:
    """Whether text assembles a JSON object by interpolation or concatenation outside a `jq` invocation.

    A `jq` filter's own braces and `$name` references are the jq way, so a statement that builds JSON with
    `jq --arg`/`--argjson` is not concatenation, even when a concatenated statement shares its line; a `printf`
    placeholder, an interpolated `echo`, an interpolated double-quoted assignment, or a quoted fragment
    abutting a variable next to a `{` is.
    """
    return any(
        _CONCATENATED_JSON_PATTERN.search(segment) is not None
        for segment in re.split(r"[;\n]", text)
        if _JQ_BUILD.search(segment) is None
        for _CONCATENATED_JSON_PATTERN in _CONCATENATED_JSON
    )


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


def _bash_written_paths(command: str) -> tuple[str, ...]:
    """The files one Bash command writes: redirection and `tee` targets, in order."""
    tokens = _tokens(command)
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
    match = _REDIRECTION_TARGET.match(token)
    if not match:
        return ""
    target = match.group(1).strip() or following.strip()
    return "" if not target or target.startswith(("&", "<")) or target in _COMMAND_SEPARATORS else target


def _tokens(command: str) -> list[str]:
    """One shell command split into tokens, falling back to whitespace when quoting is unbalanced."""
    try:
        return shlex.split(command)
    except ValueError:
        return command.split()


def _normalized_path(path: str) -> str:
    """A path with backslashes as slashes and no leading `./`."""
    normalized = path.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized
