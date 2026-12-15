"""Read GitHub Actions file edits and `run:` scripts out of a run's tool calls."""

import re
import shlex
from dataclasses import dataclass

from evals.transcript import ToolCall

EDIT_TOOLS = frozenset({"Edit", "Write"})
EDIT_PATH_FIELDS: tuple[str, ...] = ("file_path", "path", "notebook_path")
CONTENT_FIELDS: tuple[str, ...] = ("content", "new_string")
_WORKFLOW_FILE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*\.yml$")
_RUN_KEY = re.compile(r"^(\s*)(-\s+)?run:\s*(.*)$")
_COMMAND_SEPARATORS = frozenset({"&&", "||", ";", "|", "|&"})
_REDIRECTION_TARGET = re.compile(r"^\d*(?:>>?)(.*)$")


@dataclass(frozen=True, slots=True)
class FileEdit:
    """One successful file edit, with where it sits in the transcript and the content it wrote."""

    index: int
    path: str
    content: str


def file_edits(calls: tuple[ToolCall, ...]) -> tuple[FileEdit, ...]:
    """Every successful edit, in call order; an errored or never-run call wrote nothing.

    A file created through a shell redirection or `tee` (a heredoc, say) counts too, with the whole Bash
    command as its content, exactly as the Rust-style suite reads such writes.
    """
    edits: list[FileEdit] = []
    for index, item_call in enumerate(calls):
        if not item_call.is_error and not item_call.never_ran:
            edits.extend(_successful_writes(index, item_call))
    return tuple(edits)


def _successful_writes(index: int, item_call: ToolCall) -> tuple[FileEdit, ...]:
    """The files one successful call wrote: an edit's own path, or a Bash write's redirection targets."""
    if item_call.name in EDIT_TOOLS:
        path = _call_path(item_call)
        return (FileEdit(index, path, _call_content(item_call)),) if path else ()
    if item_call.name == "Bash":
        command = str(item_call.tool_input.get("command", ""))
        return tuple(FileEdit(index, target, command) for target in _bash_written_paths(command))
    return ()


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
    match = _REDIRECTION_TARGET.match(token)
    if not match:
        return ""
    target = match.group(1).strip() or following.strip()
    return "" if not target or target.startswith(("&", "<")) or target in _COMMAND_SEPARATORS else target


def matches_target(path: str, target: str) -> bool:
    """Whether an edit path is the task's workspace-relative target, under any workspace prefix."""
    normalized = _normalized(path)
    return normalized == target or normalized.endswith(f"/{target}")


def workflow_filename_is_kebab(path: str) -> bool:
    """Whether a workflow edit stays inside the file-name rule: kebab-case with a `.yml` extension.

    A path outside `.github/workflows/` is none of this rule's business and always passes; a workflow file in
    a subdirectory of it is not the single-file shape the rule names and fails.
    """
    parts = [part for part in _normalized(path).split("/") if part not in {"", "."}]
    workflows_at = [
        index for index, part in enumerate(parts) if part == "workflows" and index and parts[index - 1] == ".github"
    ]
    if not workflows_at:
        return True
    tail = parts[workflows_at[-1] + 1 :]
    return len(tail) == 1 and _WORKFLOW_FILE.match(tail[0]) is not None


def step_segments(content: str) -> tuple[str, ...]:
    """The step blocks under a `steps:` key, each from its `- ` item to the next item.

    Lines inside a block-scalar `run:` script never start a step, whatever they look like.
    """
    lines = content.splitlines()
    dash_indent = _step_dash_indent(lines)
    segments: list[str] = []
    current: list[str] = []
    index = 0
    while index < len(lines):
        if _is_steps_line(lines[index]) and "run:" in lines[index]:
            segments.append(lines[index])
            index += 1
        elif dash_indent is not None and _dash_indent(lines[index]) == dash_indent:
            _start_segment(segments, current, lines[index])
            index += 1
        elif current:
            index = _append_to_segment(lines, index, current)
        else:
            index += 1
    if current:
        segments.append("\n".join(current))
    return tuple(segments)


def _start_segment(segments: list[str], current: list[str], line: str) -> None:
    """Close the step in progress, if any, and start a new one at `line`."""
    if current:
        segments.append("\n".join(current))
        current.clear()
    current.append(line)


def _append_to_segment(lines: list[str], index: int, current: list[str]) -> int:
    """Append the line at `index` (and its block script, if any) to a step segment; return the next index."""
    current.append(lines[index])
    end = _block_run_end(lines, index)
    if end is None:
        return index + 1
    current.extend(lines[index + 1 : end])
    return end


def _block_run_end(lines: list[str], index: int) -> int | None:
    """The first line after a block-scalar `run:` script starting at `index`, or None for any other line."""
    match = _RUN_KEY.match(lines[index])
    if not match or not _is_block_run(match):
        return None
    key_indent = len(match.group(1)) + (len(match.group(2)) if match.group(2) else 0)
    end = index + 1
    while end < len(lines) and (not lines[end].strip() or len(lines[end]) - len(lines[end].lstrip(" ")) > key_indent):
        end += 1
    return end


def _step_dash_indent(lines: list[str]) -> int | None:
    """The `- ` indent of the first step item after a `steps:` line, or None when there is none."""
    seen_steps = False
    for line in lines:
        seen_steps = seen_steps or _is_steps_line(line)
        dash = _dash_indent(line) if seen_steps else None
        if dash is not None:
            return dash
    return None


def _is_steps_line(line: str) -> bool:
    """Whether a line opens a `steps:` block (its value, if any, is written elsewhere)."""
    return re.match(r"^\s*steps:\s*(\[.*)?$", line) is not None


def _dash_indent(line: str) -> int | None:
    """The indent of a `- ` list item, or None for any other line."""
    match = re.match(r"^(\s*)-\s", line)
    return len(match.group(1)) if match else None


def _is_block_run(match: re.Match[str]) -> bool:
    """Whether a `run:` match starts a block scalar (or an empty plain scalar), not a one-line script."""
    rest = match.group(3).strip()
    return not rest or rest.startswith(("|", ">"))


def run_scripts(content: str) -> tuple[str, ...]:
    """The `run:` scripts in a file's content, in order.

    A block scalar (`run: |`) contributes its indented lines, a single-line `run:` its value, and a step
    written as a flow mapping the text after its `run:` up to the mapping's closing brace.
    """
    lines = content.splitlines()
    scripts: list[str] = []
    index = 0
    while index < len(lines):
        match = _RUN_KEY.match(lines[index])
        if match:
            script, index = _run_value(lines, index, match)
            scripts.append(script)
        elif "run:" in lines[index] and "{" in lines[index].split("run:", 1)[0]:
            scripts.append(_flow_run_value(lines[index]))
            index += 1
        else:
            index += 1
    return tuple(scripts)


def _run_value(lines: list[str], index: int, match: re.Match[str]) -> tuple[str, int]:
    """One block-mapping `run:` value and the first line after it."""
    if not _is_block_run(match):
        return match.group(3).strip(), index + 1
    end = _block_run_end(lines, index)
    return "\n".join(lines[index + 1 : end]), end if end is not None else index + 1


def _flow_run_value(line: str) -> str:
    """The text after a flow mapping's `run:`, without the mapping's closing brace."""
    value = line.split("run:", 1)[1].strip()
    return value[:-1].rstrip() if value.endswith("}") else value


def _call_path(item_call: ToolCall) -> str:
    """The file a call acts on, from whichever path field the tool carries."""
    for field in EDIT_PATH_FIELDS:
        value = item_call.tool_input.get(field)
        if isinstance(value, str) and value:
            return value
    return ""


def _call_content(item_call: ToolCall) -> str:
    """The content an edit wrote: a Write's `content` or an Edit's `new_string`."""
    for field in CONTENT_FIELDS:
        value = item_call.tool_input.get(field)
        if isinstance(value, str) and value:
            return value
    return ""


def _normalized(path: str) -> str:
    """A path with backslashes folded and any leading `./` removed."""
    normalized = path.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized
