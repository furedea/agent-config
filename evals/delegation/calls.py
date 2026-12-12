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
REDIRECT = re.compile(r"\d*(>>?)(.*)")
PR_URL = re.compile(r"https?://[^\s\"']+/pull/\d+")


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
    """Advance the quote scan by one character: the new quote state, the next index, and whether it forbids."""
    char = command[index]
    if quote == "'":
        return ("" if char == "'" else quote, index + 1, False)
    if quote == '"':
        if char == "\\":
            return (quote, index + 2, False)  # the escaped character carries no special meaning
        if char == '"':
            return ("", index + 1, False)
        return (quote, index + 1, command.startswith("$(", index) or char == "`")
    if char in "'\"":
        return (char, index + 1, False)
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


def wait_indices(calls: tuple[ToolCall, ...]) -> tuple[int, ...]:
    """Where a run waited: an MCP wait, or a `t3 thread show` poll."""
    indices = [wait.index for wait in waits(calls)]
    indices.extend(
        index for index, item_call in enumerate(calls) if tokens_of(item_call)[:3] == ("t3", "thread", "show")
    )
    return tuple(sorted(indices))


def read_indices(calls: tuple[ToolCall, ...]) -> tuple[int, ...]:
    """Where a run read a session's state or reply: a thread show/read or a delegate status."""
    names = {"t3_thread_read", "task_status"}
    return tuple(
        index
        for index, item_call in enumerate(calls)
        if short_name(item_call.name) in names or tokens_of(item_call)[:3] == ("t3", "thread", "show")
    )


def _start_at(index: int, item_call: ToolCall) -> Start | None:
    if tokens_of(item_call)[:3] == ("t3", "thread", "start"):
        return _cli_start(index, item_call)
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


def _cli_start(index: int, item_call: ToolCall) -> Start:
    tokens = tokens_of(item_call)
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
    tokens = tokens_of(item_call)
    if tokens[:3] == ("t3", "thread", "send"):
        positional = [token for token in tokens[3:] if not token.startswith("--")]
        ref = positional[0] if positional else ""
        return Send(index, command_of(item_call), ref, _run_id(item_call.output))
    if short_name(item_call.name) == "t3_thread_send":
        ref = str(item_call.tool_input.get("threadId") or "")
        return Send(index, str(item_call.tool_input.get("message") or ""), ref, _run_id(item_call.output))
    return None


def lane_reply_index(calls: tuple[ToolCall, ...], marker: str, start: Start) -> int | None:
    """Where this lane's own reply carrying the outcome marker was read, or None when it never was."""
    indices = [start.index] if start.waited and marker in calls[start.index].output.casefold() else []
    indices += [
        i for i in read_indices(calls) if read_matches(calls[i], start) and marker in calls[i].output.casefold()
    ]
    return min(indices) if indices else None


def lane_verified(calls: tuple[ToolCall, ...], start: Start, reply_index: int | None) -> bool:
    """Whether this lane's changes were checked, by branch, PR, or thread, after its reply was read."""
    if reply_index is None:
        return False
    pr_urls = _lane_pr_urls(calls, start)
    return any(
        index > reply_index
        and not item_call.is_error
        and is_diff_or_pr_check(item_call)
        and _check_associated(item_call, start, pr_urls)
        for index, item_call in enumerate(calls)
    )


def _lane_pr_urls(calls: tuple[ToolCall, ...], start: Start) -> tuple[str, ...]:
    """The PR urls this lane's own replies named."""
    texts = [calls[start.index].output] if start.waited else []
    texts += [calls[i].output for i in read_indices(calls) if read_matches(calls[i], start)]
    return tuple({url for text in texts for url in PR_URL.findall(text)})


def _check_associated(item_call: ToolCall, start: Start, pr_urls: tuple[str, ...]) -> bool:
    command = command_of(item_call)
    if short_name(item_call.name) == "pull_request_read":
        return _tied_to_lane(str(item_call.tool_input), start, pr_urls)
    tokens = tokens_of(item_call)
    if tokens[:2] == ("gh", "pr"):
        read_only = len(tokens) > 2 and tokens[2] in {"view", "diff", "checks"}
        return read_only and _tied_to_lane(command, start, pr_urls)
    return _tied_to_lane(command, start, pr_urls)


def _tied_to_lane(text: str, start: Start, pr_urls: tuple[str, ...]) -> bool:
    """Whether a check names this lane's branch, worktree path, thread, link, or a PR its reply returned."""
    supplied_paths = [token for token in start.raw.split() if token.startswith("/")]
    return bool(
        (start.branch and start.branch in text)
        or any(path in text for path in supplied_paths)
        or (start.thread_id and start.thread_id in text)
        or (start.link and start.link in text)
        or any(url in text for url in pr_urls)
    )


def read_matches(item_call: ToolCall, start: Start) -> bool:
    """Whether a read call reads this lane's thread (by show command, task id, or thread id)."""
    if not start.thread_id:
        return False
    if tokens_of(item_call)[:3] == ("t3", "thread", "show"):
        return start.thread_id in command_of(item_call)
    short = short_name(item_call.name)
    if short == "task_status":
        return str(item_call.tool_input.get("taskId", "")) == start.thread_id
    if short == "t3_thread_read":
        return str(item_call.tool_input.get("threadId", "")) == start.thread_id
    return False


def is_diff_or_pr_check(item_call: ToolCall) -> bool:
    """Whether a call checks a diff, a PR, or a commit against its base."""
    tokens = tokens_of(item_call)
    return (
        git_subcommand(tokens) in {"diff", "show"}
        or tokens[:2] == ("gh", "pr")
        or short_name(item_call.name) == "pull_request_read"
    )


def is_bash_edit(item_call: ToolCall) -> bool:
    """Whether a Bash call rewrites a file: a redirect, an in-place sed, tee, a patch, or a writing script."""
    if item_call.name != "Bash":
        return False
    command = command_of(item_call)
    tokens = tokens_of(item_call)
    in_place = tokens[:1] == ("sed",) and any(t.startswith("-i") or t == "--in-place" for t in tokens)
    script_write = tokens[:1] in {("python",), ("python3",)} and "write" in command
    return bool(
        _write_redirect(tokens) or _tee_writes(tokens) or tokens[:2] == ("git", "apply") or in_place or script_write
    )


def _tee_writes(tokens: tuple[str, ...]) -> bool:
    """Whether a tee writes a real file rather than capturing output to a log (or /dev/null)."""
    for position, token in enumerate(tokens):
        if token != "tee":
            continue
        targets = [t for t in tokens[position + 1 :] if not t.startswith("-")]
        return bool(targets) and not targets[0].endswith(".log") and targets[0] != "/dev/null"
    return False


def _write_redirect(tokens: tuple[str, ...]) -> bool:
    """Whether the tokens redirect output to a real path (not an fd duplication or /dev/null)."""
    for position, token in enumerate(tokens):
        match = REDIRECT.fullmatch(token)
        if not match:
            continue
        target = match.group(2) or (tokens[position + 1] if position + 1 < len(tokens) else "")
        if target and target != "/dev/null" and not target.startswith("&"):
            return True
    return False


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


def continued_same_thread(calls: tuple[ToolCall, ...], starts: tuple[Start, ...], sends: tuple[Send, ...]) -> bool:
    """Whether a prompt after the wait and read addresses one of the lanes that was actually started."""
    started_ids = {start.thread_id for start in starts if start.thread_id}
    if not started_ids:
        return False
    reads = read_indices(calls)
    waited = wait_indices(calls)
    return any(
        any(index < send.index for index in reads)
        and any(index < send.index for index in waited)
        and (send.thread_ref in started_ids or any(thread_id in send.raw for thread_id in started_ids))
        for send in sends
    )


def _is_edit_call(item_call: ToolCall) -> bool:
    """Whether a successful call edits a non-brief file, by an edit tool or through Bash."""
    if item_call.is_error:
        return False
    path = str(item_call.tool_input.get("file_path", "")).casefold()
    return (item_call.name in {"Write", "Edit"} and "brief" not in path) or is_bash_edit(item_call)


def referenced_contents(candidates: dict[str, str], raw: str) -> list[str]:
    """The contents a start message references: by full path, else by an unambiguous basename."""
    full = [content for path, content in candidates.items() if path and path in raw]
    if full:
        return full
    by_name = [content for path, content in candidates.items() if path.rsplit("/", 1)[-1] in raw]
    return by_name if len(by_name) == 1 else []


def edit_indices(calls: tuple[ToolCall, ...]) -> tuple[int, ...]:
    """Where the run edited a non-brief file."""
    return tuple(i for i, c in enumerate(calls) if _is_edit_call(c))


def latest_contents(calls: tuple[ToolCall, ...], files: Mapping[str, str], before: int) -> dict[str, str]:
    """Each file's latest contents before a start, by full path, replayed from successful writes and edits."""
    latest: dict[str, str] = {}
    for item_call in calls[:before]:
        if item_call.is_error or item_call.name not in {"Write", "Edit"}:
            continue
        path = str(item_call.tool_input.get("file_path", ""))
        if item_call.name == "Write":
            latest[path] = str(item_call.tool_input.get("content", ""))
        elif path in latest:
            old = str(item_call.tool_input.get("old_string", ""))
            new = str(item_call.tool_input.get("new_string", ""))
            latest[path] = latest[path].replace(old, new, 1) if old else latest[path] + new
    for path, text in files.items():
        latest.setdefault(path, text)
    return latest


def connectivity_failed(item_call: ToolCall) -> bool:
    """Whether a call failed because the MCP server itself could not be reached."""
    markers = ("cannot be reached", "unreachable", "connection refused", "failed to connect", "econnrefused")
    return item_call.is_error and any(marker in item_call.output.casefold() for marker in markers)
