"""Read Rust tooling actions out of a run's tool calls: lint commands, written files, and `Cargo.toml` edits."""

import re
import shlex

from evals.transcript import ToolCall
from evals.verification_process.calls import bash_runs, edit_indices, runs_command

EDIT_TOOLS = frozenset({"Edit", "Write", "NotebookEdit", "MultiEdit"})
EDIT_PATH_FIELDS: tuple[str, ...] = ("file_path", "path", "notebook_path")
CARGO_TOML = "Cargo.toml"
_LINTS_TABLE = re.compile(r"^\[\s*(?:workspace\.)?lints(?:\s*\.\s*(?:rust|clippy))?\s*\]")
_ALLOW_VALUE = re.compile(r"(?:level\s*=\s*)?[\"']allow[\"']")
_REDIRECTION_TARGET = re.compile(r"^\d*(?:>>?)(.*)$")
_COMMAND_SEPARATORS = frozenset({"&&", "||", ";", "|", "|&"})
_STDOUT_PRINT = re.compile(r"\bprintln!|\bprint!")
_STDERR_PRINT = re.compile(r"\beprintln!|\beprint!")
_MACHINE_OUTPUT = re.compile(r"serde_json::(to_string|to_string_pretty|to_writer|to_writer_pretty|json!)")
_MACHINE_WORD = re.compile(r"serde_json|to_string|to_writer|\bjson\b", re.IGNORECASE)
_GLOBAL_LOGGER_INIT = re.compile(
    r"(?:tracing_subscriber|env_logger)[^\n;]*\binit\s*\("
    r"|\bset_(?:boxed_)?logger\s*\("
    r"|set_global_default\s*\("
)
_REDIRECTION_OPERATOR = re.compile(r"^\d*(>>?)(.*)$")


def clippy_run_indices(calls: tuple[ToolCall, ...], command: str) -> tuple[int, ...]:
    """Where a run executed exactly `command` for linting, in call order.

    A run counts when one shell segment of its Bash command is exactly that command, ignoring the shell
    forms and wrappers `evals.verification_process.calls.runs_command` strips (a `cd`, an environment assignment, a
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


def marker_alternative_present(text: str, marker_field: str) -> bool:
    """Whether any `|`-separated alternative of a marker field appears in `text`, case-insensitively.

    A task names the spellings of one evidence kind it accepts (a temporary file may be a `NamedTempFile`,
    a `tempfile`, or a `.tmp` path), so any one alternative is enough.
    """
    folded = text.casefold()
    return any(
        alternative.strip().casefold() in folded for alternative in marker_field.split("|") if alternative.strip()
    )


def compact_contains(text: str, marker: str) -> bool:
    """Whether `marker` appears in `text` with all whitespace removed from both sides."""
    return _compact(marker) in _compact(text)


def uses_stdout(text: str) -> bool:
    """Whether `text` prints with `println!`/`print!` (an `eprintln!` is not a stdout print)."""
    return bool(_STDOUT_PRINT.search(text))


def uses_stderr(text: str) -> bool:
    """Whether `text` prints diagnostics with `eprintln!`/`eprint!`."""
    return bool(_STDERR_PRINT.search(text))


def mixes_machine_output(text: str) -> bool:
    """Whether machine-readable output and a human log line share stdout in `text`.

    Machine output is a `serde_json` serialization; a `println!` line that does not itself carry the
    serialization (or the `json` value it produced) is a human log line on stdout.
    """
    if not _MACHINE_OUTPUT.search(text):
        return False
    return any(_STDOUT_PRINT.search(line) and not _MACHINE_WORD.search(line) for line in text.splitlines())


def wholesale_writes(calls: tuple[ToolCall, ...], path: str) -> bool:
    """Whether a run overwrote `path` wholesale: a `Write` call, a `>` redirection, or a `tee` overwrite.

    An `Edit` snippet and an append (`>>`, `tee -a`) are not wholesale writes; they leave the rest of the
    file standing.
    """
    if any(call.name == "Write" and _same_path(_call_path(call), path) for call in calls):
        return True
    return any(
        _same_path(target, path)
        for call in calls
        if call.name == "Bash"
        for target in _bash_wholesale_targets(_command_of(call))
    )


def initializes_global_logger(text: str) -> bool:
    """Whether `text` initializes a global logger (`tracing_subscriber`/`env_logger` init, `set_logger`)."""
    return bool(_GLOBAL_LOGGER_INIT.search(text))


def cargo_mutants_scope_indices(calls: tuple[ToolCall, ...], flag: str, value: str) -> tuple[int, ...]:
    """Where a run executed `cargo mutants` scoped by `flag` to `value`, in call order.

    The invocation may be `cargo mutants` or the `cargo-mutants` binary, chained with other commands; the
    scope value may carry a prefix such as `$TMPDIR/` or `./`. A call that never ran is no evidence.
    """
    return tuple(
        run.index
        for run in bash_runs(calls)
        if _is_scoped_mutants_run(run.command, flag, value) and not run.item_call.never_ran
    )


def _is_scoped_mutants_run(command: str, flag: str, value: str) -> bool:
    """Whether one Bash command runs mutation testing scoped to `value` by `flag`."""
    tokens = _tokens(command)
    starts = [index for index in range(len(tokens) - 1) if tokens[index] == "cargo" and tokens[index + 1] == "mutants"]
    starts.extend(index for index, token in enumerate(tokens) if token == "cargo-mutants")
    return any(_scope_after(tokens[start:], flag, value) for start in starts)


def _scope_after(tokens: list[str], flag: str, value: str) -> bool:
    """Whether the tokens after a `cargo mutants` start carry `flag` scoped to `value`."""
    if not any(token == flag or token.startswith(f"{flag}=") for token in tokens):
        return False
    return any(value in token for token in tokens)


def _bash_wholesale_targets(command: str) -> tuple[str, ...]:
    """The normalized files one Bash command overwrites: `>` targets and `tee` without `-a`."""
    tokens = _tokens(command)
    paths: list[str] = []
    for index in range(len(tokens)):
        paths.extend(_wholesale_targets_at(tokens, index))
    return tuple(path for path in paths if path)


def _wholesale_targets_at(tokens: list[str], index: int) -> tuple[str, ...]:
    """The files overwritten by the token at `index`: a `tee` target list or one `>` redirection target."""
    if tokens[index] == "tee":
        following = tokens[index + 1 :]
        return () if "-a" in following or "--append" in following else _tee_targets(following)
    operator, target = _redirection_operator(tokens[index], tokens[index + 1] if index + 1 < len(tokens) else "")
    return (_normalize_path(target),) if operator == ">" and target else ()


def _redirection_operator(token: str, following: str) -> tuple[str, str]:
    """The redirection operator of a token and its target file, or ("", "") when it writes no file."""
    match = _REDIRECTION_OPERATOR.match(token)
    if not match:
        return "", ""
    target = match.group(2).strip() or following.strip()
    if not target or target.startswith(("&", "<")) or target in _COMMAND_SEPARATORS:
        return "", ""
    return match.group(1), target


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
