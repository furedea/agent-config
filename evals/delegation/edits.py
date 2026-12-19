"""Recognise edits and writes in a delegation run's tool calls, by edit tools or through Bash."""

import re

from evals.delegation.commands import (
    command_of,
    command_segments,
    find_sequence,
    segment_words,
    tokens_of,
)
from evals.transcript import ToolCall

WRITE_CALL = re.compile(r"open\([^)]*,\s*['\"][wax]|\bwrite_text\b|\bwrite_bytes\b|\.write\(")


def edit_indices(calls: tuple[ToolCall, ...]) -> tuple[int, ...]:
    """Where the run edited a non-brief file."""
    return tuple(i for i, c in enumerate(calls) if _is_edit_call(c))


def _is_edit_call(item_call: ToolCall) -> bool:
    """Whether a successful call edits a non-brief file, by an edit tool or through Bash."""
    if item_call.is_error:
        return False
    path = str(item_call.tool_input.get("file_path", "")).casefold()
    return (item_call.name in {"Write", "Edit"} and not _is_brief_path(path)) or is_bash_edit(item_call)


def _is_brief_path(path: str) -> bool:
    """Whether a path is a scratchpad brief (a briefs/ directory or a brief-named markdown file)."""
    parts = path.split("/")
    name = parts[-1] if parts else ""
    return "briefs" in parts[:-1] or name == "brief.md" or name.startswith("brief-") or name.endswith("-brief.md")


def is_bash_edit(item_call: ToolCall) -> bool:
    """Whether a Bash call rewrites or deletes a file: redirect, in-place sed, tee, patch, rm, script."""
    if item_call.name != "Bash":
        return False
    command = command_of(item_call)
    tokens = tokens_of(item_call)
    segments = command_segments(command)
    words = [pair for segment in segments for pair in segment_words(segment)]
    in_place = any(
        _sed_in_place(segment, at) for segment in segments for at, word in segment_words(segment) if word == "sed"
    )
    script_write = any(word in {"python", "python3"} for _, word in words) and WRITE_CALL.search(command) is not None
    applied = find_sequence(tokens, ("git", "apply")) >= 0
    deleted = any(word == "rm" for _, word in words)
    return bool(_write_redirect(command) or _tee_writes(tokens) or applied or in_place or script_write or deleted)


def _sed_in_place(tokens: tuple[str, ...], at: int) -> bool:
    """Whether the sed segment at index names -i/--in-place among its own flags."""
    end = next((i for i in range(at + 1, len(tokens)) if tokens[i] in {"&&", ";", "|"}), len(tokens))
    flags = tokens[at + 1 : end]
    short_i = any(t.startswith("-") and not t.startswith("--") and "i" in t[1:].split(".")[0] for t in flags)
    return "--in-place" in flags or short_i


def _tee_writes(tokens: tuple[str, ...]) -> bool:
    """Whether a tee writes a real file rather than capturing output to a log (or /dev/null)."""
    at = next((i for i, token in enumerate(tokens) if token == "tee"), -1)
    targets = [t for t in tokens[at + 1 :] if not t.startswith("-")] if at >= 0 else []
    return bool(targets) and not targets[0].endswith(".log") and targets[0] != "/dev/null"


def _write_redirect(command: str) -> bool:
    """Whether the raw command redirects output to a real path (unquoted >, not an fd duplication)."""
    quote = ""
    index = 0
    while index < len(command):
        char = command[index]
        if quote == "'":
            quote = "" if char == "'" else quote
        elif quote == '"':
            index += 1 if char == "\\" else 0  # an escaped character is skipped by the loop increment too
            quote = "" if char == '"' else quote
        elif char == "\\" or char in "'\"":
            index += 1 if char == "\\" else 0
            quote = quote if char == "\\" else char
        elif char == ">" and _redirect_target(command, index):
            return True
        index += 1
    return False


def _redirect_target(command: str, arrow: int) -> str:
    """The path an unquoted > at arrow writes to, or "" for an fd duplication, /dev/null, or a log."""
    match = re.match(r">>?\s*(\S+)", command[arrow:])
    target = match.group(1).strip("'\"") if match else ""
    return (
        target
        if target and target != "/dev/null" and not target.startswith("&") and not target.endswith(".log")
        else ""
    )
