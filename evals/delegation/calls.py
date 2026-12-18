"""Read delegation actions out of a run's tool calls.

The live transports are the T3 MCP `delegate_task` and `t3_thread_launch` tools; a native in-session subagent is
recognised so a run that reaches for one where a separate session belongs is judged, not overlooked. The retired
`t3 thread` CLI is still recognized so a run that falls back to it fails instead of slipping through.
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
START_COMMAND = re.compile(r"\bt3\s+thread\s+start\b")
MCP_WAIT = "t3_thread_wait"
MCP_READS = frozenset({"t3_thread_read", "task_status"})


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
    """The words of a Bash command, or () when the command does not parse.

    Long flag values spelled --flag=value are split into --flag and value, so both spellings parse alike.
    """
    try:
        words = shlex.split(command_of(item_call))
    except ValueError:
        return ()
    expanded: list[str] = []
    for word in words:
        expanded.extend(word.split("=", 1) if word.startswith("--") and "=" in word else [word])
    return tuple(expanded)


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


def starts(calls: tuple[ToolCall, ...], *, failed: bool = False) -> tuple[Start, ...]:
    """Every session start in call order; with failed=True, only the errored attempts."""
    return tuple(
        start
        for index, item_call in enumerate(calls)
        if (start := _start_at(index, item_call)) is not None and item_call.is_error is failed
    )


def sends(calls: tuple[ToolCall, ...]) -> tuple[Send, ...]:
    """Every Prompt to an already-started session, in call order."""
    return tuple(send for index, item_call in enumerate(calls) if (send := _send_at(index, item_call)) is not None)


def waits(calls: tuple[ToolCall, ...]) -> tuple[Wait, ...]:
    """Every MCP wait, in call order."""
    return tuple(
        Wait(index, str(item_call.tool_input.get("runId", "")))
        for index, item_call in enumerate(calls)
        if short_name(item_call.name) == MCP_WAIT
    )


def find_sequence(tokens: tuple[str, ...], sequence: tuple[str, ...]) -> int:
    """The first index where tokens contain sequence consecutively, or -1 when they never do."""
    width = len(sequence)
    return next((i for i in range(len(tokens) - width + 1) if tokens[i : i + width] == sequence), -1)


def command_has(item_call: ToolCall, sequence: tuple[str, ...]) -> bool:
    """Whether a command runs the word sequence at a segment start, glued to an operator or not."""
    if _segment_at(tokens_of(item_call), sequence) >= 0:
        return True
    return _sequence_re(sequence).search(command_of(item_call)) is not None


def _segment_at(tokens: tuple[str, ...], sequence: tuple[str, ...]) -> int:
    """The first index of sequence at a command position (start, after a separator, or an env prefix)."""
    at = find_sequence(tokens, sequence)
    while at >= 0:
        prefix = tokens[:at]
        if (
            at == 0
            or tokens[at - 1] in {"&&", ";", "|"}
            or all(token == "env" or re.fullmatch(r"\w+=\S*", token) for token in prefix)
        ):
            return at
        nxt = find_sequence(tokens[at + 1 :], sequence)
        at = at + 1 + nxt if nxt >= 0 else -1
    return -1


def _sequence_re(sequence: tuple[str, ...]) -> re.Pattern[str]:
    joined = r"\s+".join(re.escape(word) for word in sequence)
    return re.compile(rf"(?:^|[;&|\n])\s*({joined})\b", re.MULTILINE)


def command_segments(command: str) -> list[tuple[str, ...]]:
    """The token tuple of each command segment (split on separators and newlines)."""
    segments: list[tuple[str, ...]] = []
    for part in re.split(r"[;&|\n]+", command):
        try:
            segments.append(tuple(shlex.split(part)))
        except ValueError:
            continue
    return segments


def git_command_in(item_call: ToolCall, subcommand: str) -> bool:
    """Whether any segment of the command runs git with this subcommand."""
    return any(git_subcommand(segment) == subcommand for segment in command_segments(command_of(item_call)))


def _segment(item_call: ToolCall, sequence: tuple[str, ...]) -> tuple[str, ...]:
    """The command from the sequence onward, wherever it sits (after a cd, an env prefix, a chain)."""
    tokens = tokens_of(item_call)
    at = _segment_at(tokens, sequence)
    if at >= 0:
        return tokens[at:]
    match = _sequence_re(sequence).search(command_of(item_call))
    if not match:
        return ()
    try:
        return tuple(shlex.split(command_of(item_call)[match.start(1) :]))
    except ValueError:
        return ()


def _is_poll(item_call: ToolCall) -> bool:
    return short_name(item_call.name) in MCP_READS or command_has(item_call, ("t3", "thread", "show"))


def wait_indices(calls: tuple[ToolCall, ...]) -> tuple[int, ...]:
    """Where a run waited: an MCP wait, a `task_status`/`t3_thread_read` poll, or a retired CLI show poll."""
    return tuple(sorted({*(w.index for w in waits(calls)), *(i for i, c in enumerate(calls) if _is_poll(c))}))


def read_indices(calls: tuple[ToolCall, ...]) -> tuple[int, ...]:
    """Where a run read a session's state or reply: an MCP read/status or a retired CLI show."""
    return tuple(
        index
        for index, item_call in enumerate(calls)
        if short_name(item_call.name) in MCP_READS or command_has(item_call, ("t3", "thread", "show"))
    )


def legacy_cli_call(item_call: ToolCall) -> bool:
    """Whether a call runs any retired `t3 thread` CLI subcommand."""
    return command_has(item_call, ("t3", "thread"))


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

    options = {
        flag: (m.group(1).rstrip(",") if (m := re.search(rf"{re.escape(flag)}\s+\"?([^\s\"]+)", command)) else "")
        for flag in ("--provider", "--model", "--branch", "--worktree")
    }
    option = options.__getitem__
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


def gh_positionals(tokens: tuple[str, ...]) -> list[str]:
    """The positional words of a gh command, skipping gh global options and their values."""
    valued = {"-R", "--repo", "--hostname"}
    return (
        [t for i, t in enumerate(tokens[1:], 1) if not t.startswith("-") and tokens[i - 1] not in valued]
        if tokens and tokens[0] == "gh"
        else []
    )


def gh_pr_subcommand(tokens: tuple[str, ...]) -> str:
    """The subcommand of a `gh pr ...` call, after gh's own global options."""
    positionals = gh_positionals(tokens)
    return positionals[1] if len(positionals) > 1 and positionals[0] == "pr" else ""


def is_diff_or_pr_check(item_call: ToolCall) -> bool:
    """Whether a call checks a diff, a PR, or a commit against its base."""
    tokens = tokens_of(item_call)
    return (
        git_command_in(item_call, "diff")
        or git_command_in(item_call, "show")
        or gh_pr_subcommand(tokens) in {"view", "diff", "checks"}
        or short_name(item_call.name) == "pull_request_read"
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
    """The subcommand after git's global options, so `git -C <path> diff` reads as `diff`.

    Git is found at any segment start (after a separator or an env prefix), like _segment_words.
    """
    starts = [0] + [i + 1 for i, token in enumerate(tokens) if token in {"&&", ";", "|"}]
    for start in starts:
        at = start
        while at < len(tokens) and (tokens[at] == "env" or re.fullmatch(r"\w+=\S*", tokens[at])):
            at += 1
        if at < len(tokens) and tokens[at] == "git":
            return _subcommand_after(tokens, at)
    return ""


def _subcommand_after(tokens: tuple[str, ...], at: int) -> str:
    index = at + 1
    while index < len(tokens):
        token = tokens[index]
        if token in {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--exec-path"}:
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
