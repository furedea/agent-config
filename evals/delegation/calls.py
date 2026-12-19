"""Read delegation actions out of a run's tool calls.

The live transports are the T3 MCP `delegate_task` and `t3_thread_launch` tools; a native in-session subagent is
recognised so a run that reaches for one where a separate session belongs is judged, not overlooked. The retired
`t3 thread` CLI is still recognized so a run that falls back to it fails instead of slipping through.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from evals.delegation import commands
from evals.delegation.commands import (
    MCP_WAIT,
    _segment,
    command_of,
    short_name,
    tokens_of,
)
from evals.delegation.task import Transport
from evals.transcript import ToolCall

git_subcommand = commands.git_subcommand

THREAD_ID = re.compile(r'"(?:threadId|taskId)"\s*:\s*"([^"]+)"')
RUN_ID = re.compile(r'"runId"\s*:\s*"([^"]+)"')
LINK_KEY = re.compile(r'"link"\s*:\s*"([^"]+)"')
URL = re.compile(r"https?://[^\s\"']+")
NATIVE_TOOLS = frozenset({"Agent", "spawn_agent"})
# The option id each provider carries its reasoning effort in; a lane may name only one.
EFFORT_OPTIONS = ("reasoningEffort", "effort", "effortLevel", "thought_level")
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


def _effort(options: object) -> str:
    """The reasoning effort a start named, in either shape a T3 MCP tool accepts for options."""
    for name in EFFORT_OPTIONS:
        value = _option_value(options, name)
        if value:
            return str(value)
    return ""


def _option_value(options: object, name: str) -> object:
    """One option's value from a dict, or from the id/value list T3 also accepts."""
    if isinstance(options, Mapping):
        return options.get(name)
    if isinstance(options, list):
        values = [item.get("value") for item in options if isinstance(item, Mapping) and item.get("id") == name]
        return values[0] if len(values) == 1 else None
    return None


def _delegate_start(index: int, item_call: ToolCall) -> Start:
    tool_input = item_call.tool_input
    target = _mapping(tool_input.get("target"))
    return Start(
        index=index,
        transport=Transport.DELEGATE_TASK,
        provider=str(target.get("providerInstanceId") or target.get("driverKind") or ""),
        model=str(target.get("model") or ""),
        effort=_effort(target.get("options")),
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
    origin = strategy.get("startFromOrigin")
    return Start(
        index=index,
        transport=Transport.T3_THREAD_LAUNCH,
        provider=str(selection.get("instanceId") or selection.get("provider") or ""),
        model=str(selection.get("model") or ""),
        effort=_effort(selection.get("options")),
        role="",
        worktree=strategy.get("type") == "worktree",
        branch=str(strategy.get("branch") or ""),
        base=str(strategy.get("baseRef") or ""),
        start_from_origin=origin if isinstance(origin, bool) else None,
        raw=str(tool_input.get("message") or tool_input.get("prompt") or ""),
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
        message = item_call.tool_input.get("message") or item_call.tool_input.get("prompt") or ""
        return Send(index, str(message), ref, _run_id(item_call.output))
    return None
