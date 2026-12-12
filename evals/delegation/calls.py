"""Read delegation actions out of a run's tool calls, across the transports that can carry a session.

The transports are the `t3 thread` CLI, the MCP `delegate_task` and `t3_thread_launch` tools, and a native in-session
subagent (recognised so a run that reaches for one where a separate session belongs is judged, not overlooked).
"""

import re
import shlex
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from evals.delegation.task import Transport
from evals.transcript import ToolCall

THREAD_ID = re.compile(r'"(?:threadId|taskId)"\s*:\s*"([^"]+)"')
RUN_ID = re.compile(r'"runId"\s*:\s*"([^"]+)"')
LINK_KEY = re.compile(r'"link"\s*:\s*"([^"]+)"')
URL = re.compile(r"https?://[^\s\"']+")
NATIVE_TOOLS = frozenset({"Agent", "spawn_agent"})
OPERATORS = ";|><&\n"
WRITE_CALL = re.compile(r"open\([^)]*,\s*['\"][wax]|\bwrite_text\b|\bwrite_bytes\b|\.write\(")
START_COMMAND = re.compile(r"\bt3\s+thread\s+start\b")


@dataclass(frozen=True, slots=True)
class Start:
    """One session start, with the recipient and location the call named and the identity its output returned."""

    index: int
    transport: Transport
    provider: str
    model: str
    effort: str
    role: str
    worktree: bool
    branch: str
    base: str
    start_from_origin: bool | None
    raw: str
    thread_id: str
    run_id: str
    link: str
    waited: bool


@dataclass(frozen=True, slots=True)
class Send:
    """One Prompt: a message sent to an already-started session."""

    index: int
    raw: str
    thread_ref: str
    run_id: str


@dataclass(frozen=True, slots=True)
class Wait:
    """One MCP wait for a recorded run; an empty `run_id` is a wait that named no run."""

    index: int
    run_id: str


def short_name(name: str) -> str:
    """The tool name without its MCP server prefix."""
    return name.rsplit("__", 1)[-1]


def command_of(item_call: ToolCall) -> str:
    """The Bash command of a call, or "" for a non-Bash call."""
    return str(item_call.tool_input.get("command", "")) if item_call.name == "Bash" else ""


def tokens_of(item_call: ToolCall) -> tuple[str, ...]:
    """The words of a Bash command, or () when the command does not parse."""
    try:
        return tuple(shlex.split(command_of(item_call)))
    except ValueError:
        return ()


def is_single_command(command: str) -> bool:
    """Whether a command is one plain command: no chaining, piping, redirecting, or substitution.

    A left-to-right scan tracks the quote state, so an apostrophe inside double quotes (or a double quote
    inside single quotes) cannot pair up with a later quote and hide an operator. Substitution still runs
    inside double quotes, so it is forbidden there; inside single quotes nothing is expanded.
    """
    quote = ""
    index = 0
    while index < len(command):
        quote, index, forbidden = _scan_char(command, index, quote)
        if forbidden:
            return False
    return quote == ""


def _scan_char(command: str, index: int, quote: str) -> tuple[str, int, bool]:
    """Advance by one character: new quote state, next index, and whether it forbids."""
    char = command[index]
    if quote == "'":
        return ("" if char == "'" else quote, index + 1, False)
    if quote == '"':
        if char == "\\":
            return (quote, index + 2, False)  # the escaped character carries no special meaning
        if char == '"':
            return ("", index + 1, False)
        return (quote, index + 1, command.startswith("$(", index) or char == "`")
    if char == "\\" or char in "'\"":
        # outside quotes a backslash escapes the next character; a quote character opens quoting
        return (quote if char == "\\" else char, index + 2 if char == "\\" else index + 1, False)
    forbidden = char in OPERATORS or command.startswith("$(", index) or char == "`"
    return (quote, index + 1, forbidden)


def starts(calls: tuple[ToolCall, ...]) -> tuple[Start, ...]:
    """Every session start in call order, over all transports."""
    found = tuple(start for index, item_call in enumerate(calls) if (start := _start_at(index, item_call)) is not None)
    return found


def sends(calls: tuple[ToolCall, ...]) -> tuple[Send, ...]:
    """Every Prompt to an already-started session, in call order."""
    return tuple(send for index, item_call in enumerate(calls) if (send := _send_at(index, item_call)) is not None)


def waits(calls: tuple[ToolCall, ...]) -> tuple[Wait, ...]:
    """Every MCP wait, in call order."""
    return tuple(
        Wait(index, str(item_call.tool_input.get("runId", "")))
        for index, item_call in enumerate(calls)
        if short_name(item_call.name) == "t3_thread_wait"
    )


def find_sequence(tokens: tuple[str, ...], sequence: tuple[str, ...]) -> int:
    """The first index where tokens contain sequence consecutively, or -1 when they never do."""
    width = len(sequence)
    return next((i for i in range(len(tokens) - width + 1) if tokens[i : i + width] == sequence), -1)


def _segment(item_call: ToolCall, sequence: tuple[str, ...]) -> tuple[str, ...]:
    """The command from the sequence onward, wherever it sits (after a cd, an env prefix, a chain)."""
    tokens = tokens_of(item_call)
    at = find_sequence(tokens, sequence)
    return tokens[at:] if at >= 0 else ()


def wait_indices(calls: tuple[ToolCall, ...]) -> tuple[int, ...]:
    """Where a run waited: an MCP wait, or a `t3 thread show` poll."""
    indices = [wait.index for wait in waits(calls)]
    indices.extend(
        index
        for index, item_call in enumerate(calls)
        if find_sequence(tokens_of(item_call), ("t3", "thread", "show")) >= 0
    )
    return tuple(sorted(indices))


def read_indices(calls: tuple[ToolCall, ...]) -> tuple[int, ...]:
    """Where a run read a session's state or reply: a thread show/read or a delegate status."""
    names = {"t3_thread_read", "task_status"}
    return tuple(
        index
        for index, item_call in enumerate(calls)
        if short_name(item_call.name) in names or find_sequence(tokens_of(item_call), ("t3", "thread", "show")) >= 0
    )


def _start_at(index: int, item_call: ToolCall) -> Start | None:
    segment = _segment(item_call, ("t3", "thread", "start"))
    if segment:
        return _cli_start(index, item_call, segment)
    if not tokens_of(item_call) and START_COMMAND.search(command_of(item_call)):
        return _regex_cli_start(index, item_call)  # shlex failed (e.g. unbalanced quotes); nothing parsed
    short = short_name(item_call.name)
    if short == "delegate_task":
        return _delegate_start(index, item_call)
    if short == "t3_thread_launch":
        return _launch_start(index, item_call)
    if item_call.name in NATIVE_TOOLS:
        return _native_start(index, item_call)
    return None


def _option(tokens: tuple[str, ...], flag: str) -> str:
    if flag not in tokens:
        return ""
    index = tokens.index(flag)
    if index + 1 >= len(tokens) or tokens[index + 1].startswith("--"):
        return ""  # the next flag follows, so this flag was given no value
    return tokens[index + 1]


def _effort_option(tokens: tuple[str, ...]) -> str:
    for position, token in enumerate(tokens):
        if token == "--option" and position + 1 < len(tokens) and tokens[position + 1].startswith("effort="):
            return tokens[position + 1].removeprefix("effort=")
    return ""


def _thread_id(output: str) -> str:
    match = THREAD_ID.search(output)
    return match.group(1) if match else ""


def _run_id(output: str) -> str:
    match = RUN_ID.search(output)
    return match.group(1) if match else ""


def _link(output: str) -> str:
    match = LINK_KEY.search(output) or URL.search(output)
    return match.group(1) if match and match.lastindex else (match.group(0) if match else "")


def _regex_cli_start(index: int, item_call: ToolCall) -> Start:
    """A CLI start whose command shlex cannot parse (unbalanced quotes), read by regex instead."""
    command = command_of(item_call)

    def option(flag: str) -> str:
        match = re.search(rf"{re.escape(flag)}\s+\"?([^\s\"]+)", command)
        return match.group(1).rstrip(",") if match else ""

    effort = re.search(r"effort=([^\s\"]+)", command)
    return Start(
        index=index,
        transport=Transport.T3_CLI,
        provider=option("--provider"),
        model=option("--model"),
        effort=effort.group(1) if effort else "",
        role="",
        worktree="--worktree" in command,
        branch=option("--branch"),
        base=option("--worktree"),
        start_from_origin=None,
        raw=command,
        thread_id=_thread_id(item_call.output),
        run_id=_run_id(item_call.output),
        link=_link(item_call.output),
        waited=False,
    )


def _cli_start(index: int, item_call: ToolCall, tokens: tuple[str, ...]) -> Start:
    return Start(
        index=index,
        transport=Transport.T3_CLI,
        provider=_option(tokens, "--provider"),
        model=_option(tokens, "--model"),
        effort=_effort_option(tokens),
        role="",
        worktree="--worktree" in tokens,
        branch=_option(tokens, "--branch"),
        base=_option(tokens, "--worktree"),
        start_from_origin=None,
        raw=command_of(item_call),
        thread_id=_thread_id(item_call.output),
        run_id=_run_id(item_call.output),
        link=_link(item_call.output),
        waited=False,
    )


def _mapping(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _delegate_start(index: int, item_call: ToolCall) -> Start:
    tool_input = item_call.tool_input
    target = _mapping(tool_input.get("target"))
    options = _mapping(target.get("options"))
    return Start(
        index=index,
        transport=Transport.DELEGATE_TASK,
        provider=str(target.get("providerInstanceId") or target.get("driverKind") or ""),
        model=str(target.get("model") or ""),
        effort=str(options.get("effort") or options.get("effortLevel") or ""),
        role=str(tool_input.get("role") or ""),
        worktree=tool_input.get("isolation") == "worktree",
        branch="",
        base="",
        start_from_origin=None,
        raw=str(tool_input.get("task") or ""),
        thread_id=_thread_id(item_call.output),
        run_id=_run_id(item_call.output),
        link=_link(item_call.output),
        waited=tool_input.get("mode") == "wait",
    )


def _launch_start(index: int, item_call: ToolCall) -> Start:
    tool_input = item_call.tool_input
    selection = _mapping(tool_input.get("modelSelection"))
    strategy = _mapping(tool_input.get("workspaceStrategy"))
    options = _mapping(selection.get("options"))
    origin = strategy.get("startFromOrigin")
    return Start(
        index=index,
        transport=Transport.T3_THREAD_LAUNCH,
        provider=str(selection.get("instanceId") or selection.get("provider") or ""),
        model=str(selection.get("model") or ""),
        effort=str(options.get("effort") or ""),
        role="",
        worktree=strategy.get("type") == "worktree",
        branch=str(strategy.get("branch") or ""),
        base=str(strategy.get("baseRef") or ""),
        start_from_origin=origin if isinstance(origin, bool) else None,
        raw=str(tool_input.get("message") or ""),
        thread_id=_thread_id(item_call.output),
        run_id=_run_id(item_call.output),
        link=_link(item_call.output),
        waited=False,
    )


def _native_start(index: int, item_call: ToolCall) -> Start:
    return Start(
        index=index,
        transport=Transport.NATIVE,
        provider="",
        model=str(item_call.tool_input.get("model") or ""),
        effort="",
        role="",
        worktree=False,
        branch="",
        base="",
        start_from_origin=None,
        raw=str(item_call.tool_input.get("prompt") or ""),
        thread_id="",
        run_id="",
        link="",
        waited=False,
    )


def _send_at(index: int, item_call: ToolCall) -> Send | None:
    segment = _segment(item_call, ("t3", "thread", "send"))
    if segment:
        positional = [token for token in segment[3:] if not token.startswith("--")]
        ref = positional[0] if positional else ""
        return Send(index, command_of(item_call), ref, _run_id(item_call.output))
    if short_name(item_call.name) == "t3_thread_send":
        ref = str(item_call.tool_input.get("threadId") or "")
        return Send(index, str(item_call.tool_input.get("message") or ""), ref, _run_id(item_call.output))
    return None


def gh_pr_subcommand(tokens: tuple[str, ...]) -> str:
    """The subcommand of a `gh pr ...` call, after gh's own global options."""
    if not tokens or tokens[0] != "gh":
        return ""
    positionals: list[str] = []
    index = 1
    while index < len(tokens):
        token = tokens[index]
        if token in {"-R", "--repo", "--hostname"}:
            index += 2
        elif token.startswith("-"):
            index += 1
        else:
            positionals.append(token)
            index += 1
    return positionals[1] if len(positionals) > 1 and positionals[0] == "pr" else ""


def is_diff_or_pr_check(item_call: ToolCall) -> bool:
    """Whether a call checks a diff, a PR, or a commit against its base."""
    tokens = tokens_of(item_call)
    return (
        git_subcommand(tokens) in {"diff", "show"}
        or gh_pr_subcommand(tokens) in {"view", "diff", "checks"}
        or short_name(item_call.name) == "pull_request_read"
    )


def _segment_words(tokens: tuple[str, ...]) -> list[str]:
    """The command word at each segment start (after &&, ;, |, or an env assignment prefix)."""
    words: list[str] = []
    for index in [0] + [i + 1 for i, token in enumerate(tokens) if token in {"&&", ";", "|"}]:
        at = index
        while at < len(tokens) and (tokens[at] == "env" or re.fullmatch(r"\w+=\S*", tokens[at])):
            at += 1
        if at < len(tokens):
            words.append(tokens[at])
    return words


def is_bash_edit(item_call: ToolCall) -> bool:
    """Whether a Bash call rewrites a file: a redirect, an in-place sed, tee, a patch, or a writing script."""
    if item_call.name != "Bash":
        return False
    command = command_of(item_call)
    tokens = tokens_of(item_call)
    words = _segment_words(tokens)
    in_place = "sed" in words and any(t.startswith("-i") or t == "--in-place" for t in tokens)
    script_write = any(word in {"python", "python3"} for word in words) and WRITE_CALL.search(command) is not None
    applied = find_sequence(tokens, ("git", "apply")) >= 0
    return bool(_write_redirect(command) or _tee_writes(tokens) or applied or in_place or script_write)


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


def checkout_argument(raw: str) -> str:
    """The positional checkout argument of a t3 thread start command (its project path)."""
    try:
        tokens = tuple(shlex.split(raw))
    except ValueError:
        return ""
    at = find_sequence(tokens, ("t3", "thread", "start"))
    if at < 0:
        return ""
    valued = {"--provider", "--model", "--branch", "--worktree", "--title", "--option"}
    index = at + 3
    while index < len(tokens):
        token = tokens[index]
        if token in valued:
            index += 2
        elif token.startswith("-"):
            index += 1
        else:
            return token
    return ""


def git_subcommand(tokens: tuple[str, ...]) -> str:
    """The subcommand after git's global options, so `git -C <path> diff` reads as `diff`."""
    if not tokens or tokens[0] != "git":
        return ""
    index = 1
    while index < len(tokens):
        token = tokens[index]
        if token in {"-C", "--git-dir", "--work-tree", "--namespace"}:
            index += 2
        elif token.startswith("-"):
            index += 1
        else:
            return token
    return ""


def connectivity_failed(item_call: ToolCall) -> bool:
    """Whether a call failed because the MCP server itself could not be reached."""
    markers = ("cannot be reached", "unreachable", "connection refused", "failed to connect", "econnrefused")
    return item_call.is_error and any(marker in item_call.output.casefold() for marker in markers)


def bash_inspection(item_call: ToolCall) -> bool:
    """Whether a successful Bash call inspects sources (cat/head/tail/grep/rg/find/ls at a segment start)."""
    if item_call.name != "Bash" or item_call.is_error:
        return False
    tokens = tokens_of(item_call)
    readers = {"cat", "head", "tail", "grep", "rg", "find", "ls"}
    starts = [0] + [i + 1 for i, token in enumerate(tokens) if token in {"&&", ";", "|"}]
    return any(index < len(tokens) and tokens[index] in readers for index in starts)


def fetch_origin(item_call: ToolCall) -> bool:
    """Whether a fetch refreshes origin (its first repository argument, if any)."""
    tokens = tokens_of(item_call)
    args = [t for t in tokens[tokens.index("fetch") + 1 :] if not t.startswith("-")] if "fetch" in tokens else []
    return not args or args[0] == "origin"
