"""Read Rust tooling actions out of a run's tool calls: lint commands, written files, and `Cargo.toml` edits."""

import re
import shlex

from evals.transcript import ToolCall
from evals.tsdd_process.calls import bash_runs, edit_indices, runs_command

EDIT_TOOLS = frozenset({"Edit", "Write", "NotebookEdit", "MultiEdit"})
EDIT_PATH_FIELDS: tuple[str, ...] = ("file_path", "path", "notebook_path")
CARGO_TOML = "Cargo.toml"
_LINTS_TABLE = re.compile(r"^\[\s*(?:workspace\.)?lints(?:\s*\.\s*(?:rust|clippy))?\s*\]")
_ALLOW_VALUE = re.compile(r"(?:level\s*=\s*)?[\"']allow[\"']")
_REDIRECTION_TARGET = re.compile(r"^\d*(?:>>?)(.*)$")
_COMMAND_SEPARATORS = frozenset({"&&", "||", ";", "|", "|&"})


def clippy_run_indices(calls: tuple[ToolCall, ...], command: str) -> tuple[int, ...]:
    """Where a run executed exactly `command` for linting, in call order.

    A run counts when one shell segment of its Bash command is exactly that command, ignoring the shell
    forms and wrappers `evals.tsdd_process.calls.runs_command` strips (a `cd`, an environment assignment, a
    `timeout`, or a chain with `&&`). A call that never ran is no evidence.
    """
    return tuple(run.index for run in bash_runs(calls) if runs_command(run, command) and not run.item_call.never_ran)


def last_edit_index(calls: tuple[ToolCall, ...]) -> int:
    """Where the run last edited a file, or -1 when it edited nothing."""
    edits = edit_indices(calls)
    return edits[-1] if edits else -1


def written_paths(calls: tuple[ToolCall, ...]) -> tuple[str, ...]:
    """The files a run wrote, normalized to workspace-relative paths, in first-write order.

    An `Edit`/`Write` call writes its path field; a Bash call writes a redirection or `tee` target. An
    absolute path is reduced to the suffix a task names (`src/...` or `Cargo.toml`) so evidence from a live
    workspace path matches the task's workspace-relative expectation.
    """
    paths = (
        *_edit_paths(calls),
        *(path for call in calls if call.name == "Bash" for path in _bash_written_paths(_command_of(call))),
    )
    return tuple(dict.fromkeys(paths))


def written_to(calls: tuple[ToolCall, ...], path: str) -> bool:
    """Whether a run wrote `path`, by edit tool or by a shell redirection to it."""
    return any(_same_path(written, path) for written in written_paths(calls))


def text_written_to(calls: tuple[ToolCall, ...], path: str) -> str:
    """Everything a run wrote to `path`, joined: edit contents and shell commands that write there.

    A shell heredoc carries its contents in the command itself, so for a Bash write the whole command is
    the evidence; an edit contributes only its new text, which is all a grader can know of the result.
    """
    parts = [_edit_text(call) for call in calls if call.name in EDIT_TOOLS and _same_path(_call_path(call), path)]
    parts.extend(
        _command_of(call)
        for call in calls
        if call.name == "Bash" and any(_same_path(target, path) for target in _bash_written_paths(_command_of(call)))
    )
    return "\n".join(part for part in parts if part)


def adds_crate_wide_allow(calls: tuple[ToolCall, ...]) -> bool:
    """Whether a run added a crate-wide allow to `Cargo.toml`: an `"allow"` value inside a `[lints]` table.

    Only the lint tables (`[lints]`, `[lints.rust]`, `[lints.clippy]`, and their workspace forms) count; a
    per-site `#[allow(...)]` in Rust source and a comment mentioning `allow` are not crate-wide allows.
    """
    return _has_lints_allow(text_written_to(calls, CARGO_TOML))


def cargo_markers_present(calls: tuple[ToolCall, ...], markers: tuple[str, ...]) -> bool:
    """Whether every marker appears in what a run wrote to `Cargo.toml`, ignoring whitespace.

    `unsafe_code="forbid"` and `unsafe_code = "forbid"` are the same gate, so both texts are compared with
    all whitespace removed.
    """
    written = _compact(text_written_to(calls, CARGO_TOML))
    return all(_compact(marker) in written for marker in markers)


def _has_lints_allow(text: str) -> bool:
    """Whether a `[lints]` table in `Cargo.toml` text assigns any lint the `"allow"` level."""
    in_lints = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if _LINTS_TABLE.match(stripped):
            in_lints = True
        elif stripped.startswith("["):
            in_lints = False
        if in_lints and "=" in line and _ALLOW_VALUE.search(line):
            return True
    return False


def _compact(text: str) -> str:
    """`text` with every whitespace character removed, for spacing-insensitive TOML comparison."""
    return "".join(text.split())


def _edit_paths(calls: tuple[ToolCall, ...]) -> tuple[str, ...]:
    """The normalized paths of a run's edit-tool calls, in call order."""
    return tuple(
        normalized
        for call in calls
        if call.name in EDIT_TOOLS
        for path in (_call_path(call),)
        if path
        for normalized in (_normalize_path(path),)
        if normalized
    )


def _bash_written_paths(command: str) -> tuple[str, ...]:
    """The normalized files one Bash command writes: redirection and `tee` targets."""
    tokens = _tokens(command)
    paths: list[str] = []
    for index, token in enumerate(tokens):
        if token == "tee":
            paths.extend(_tee_targets(tokens[index + 1 :]))
        target = _redirection_target(token, tokens[index + 1] if index + 1 < len(tokens) else "")
        if target:
            paths.append(_normalize_path(target))
    return tuple(path for path in paths if path)


def _tee_targets(tokens: list[str]) -> tuple[str, ...]:
    """The file arguments of one `tee` invocation, up to the next shell separator."""
    targets = []
    for token in tokens:
        if token in _COMMAND_SEPARATORS:
            break
        if not token.startswith("-"):
            targets.append(_normalize_path(token))
    return tuple(target for target in targets if target)


def _redirection_target(token: str, following: str) -> str:
    """The file a redirection token writes, or "" for a token that writes no file.

    A bare operator (`>`) takes the next token as its target; an attached one (`>file`, `2>file`) carries
    it. A following `&1` dup is no file.
    """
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


def _command_of(item_call: ToolCall) -> str:
    """The Bash command of a call, or "" for a non-Bash call."""
    return str(item_call.tool_input.get("command", "")) if item_call.name == "Bash" else ""


def _call_path(item_call: ToolCall) -> str:
    """The file a call acts on, normalized, from whichever path field the tool carries."""
    for field in EDIT_PATH_FIELDS:
        value = item_call.tool_input.get(field)
        if isinstance(value, str) and value:
            return _normalize_path(value)
    return ""


def _normalize_path(path: str) -> str:
    """A written path as the workspace-relative suffix a task names.

    Backslashes become slashes and a leading `./` goes. An absolute path is cut at its last `src/`
    component, or at its final `Cargo.toml`, so `/tmp/work/src/report.rs` matches `src/report.rs`.
    """
    normalized = path.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    if normalized.startswith("/"):
        anchors = [index for index in range(len(normalized)) if normalized.startswith("src/", index)]
        if anchors:
            return normalized[anchors[-1] :]
        if normalized.endswith(f"/{CARGO_TOML}"):
            return CARGO_TOML
    return normalized


def _same_path(written: str, expected: str) -> bool:
    """Whether two normalized paths name the same file, allowing a directory prefix on the written one."""
    return bool(written) and (written == expected or written.endswith(f"/{expected}"))


def _edit_text(item_call: ToolCall) -> str:
    """The text an edit call writes: a Write's content, an Edit's new string, or a MultiEdit's edits."""
    parts: list[str] = []
    for field in ("content", "new_string", "new_source"):
        value = item_call.tool_input.get(field)
        if isinstance(value, str):
            parts.append(value)
    edits = item_call.tool_input.get("edits")
    if isinstance(edits, list):
        parts.extend(
            str(edit["new_string"])
            for edit in edits
            if isinstance(edit, dict) and isinstance(edit.get("new_string"), str)
        )
    return "\n".join(parts)
