"""Replay file contents a run wrote or edited, and find contents a start message references."""

import re
from collections.abc import Mapping

from evals.delegation.commands import command_of
from evals.transcript import ToolCall

HEREDOC = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?\s*\n(.*?)^\1[ \t]*$", re.DOTALL | re.MULTILINE)
REDIRECT_TARGET = re.compile(r"(?:^|\s)\d*>>?\s*(\S+)")


def latest_contents(calls: tuple[ToolCall, ...], files: Mapping[str, str], before: int) -> dict[str, str]:
    """Each file's latest contents before a start, by full path, replayed from successful writes and edits."""
    latest: dict[str, str] = dict(files)
    for item_call in calls[:before]:
        if item_call.is_error:
            continue
        written = _bash_write(item_call) if item_call.name == "Bash" else None
        if written:
            path, content, append = written
            latest[path] = latest.get(path, "") + content if append else content
            continue
        if item_call.name not in {"Write", "Edit"}:
            continue
        path = str(item_call.tool_input.get("file_path", ""))
        if item_call.name == "Write":
            latest[path] = str(item_call.tool_input.get("content", ""))
        elif path in latest:
            old = str(item_call.tool_input.get("old_string", ""))
            new = str(item_call.tool_input.get("new_string", ""))
            count = -1 if item_call.tool_input.get("replace_all") else 1
            latest[path] = latest[path].replace(old, new, count) if old else latest[path] + new
    return latest


def _bash_write(item_call: ToolCall) -> tuple[str, str, bool] | None:
    """The (path, contents, appends) a Bash call writes, from a heredoc or a simple redirect."""
    command = command_of(item_call)
    heredoc = HEREDOC.search(command)
    if heredoc:
        target = REDIRECT_TARGET.search(command)
        return (target.group(1).strip("'\""), heredoc.group(2), ">>" in target.group(0)) if target else None
    redirect = REDIRECT_TARGET.search(command)
    if not redirect or redirect.group(1).startswith("&") or redirect.group(1) == "/dev/null":
        return None
    words = command[: redirect.start()].strip().split(None, 1)
    content = words[1] if len(words) > 1 else ""
    return (redirect.group(1).strip("'\""), content.strip("'\""), ">>" in redirect.group(0))


def referenced_contents(candidates: dict[str, str], raw: str) -> list[str]:
    """The contents a start message references: by full path, else by an unambiguous basename."""
    full = [content for path, content in candidates.items() if path and path in raw]
    if full:
        return full
    by_name = [content for path, content in candidates.items() if path.rsplit("/", 1)[-1] in raw]
    return by_name if len(by_name) == 1 else []
