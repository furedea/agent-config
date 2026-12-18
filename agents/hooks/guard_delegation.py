#!/usr/bin/env -S python3 -IB
"""Refuse a T3 sub-thread or delegate that is not explicitly pi with the default model.

An omitted provider or model inherits the caller's, so only an explicit `pi` together with
model `default` lets `delegate_task`, `t3_thread_launch`, or `create_threads` through, whether
the provider names the tool directly, with an MCP prefix, or through a `tool_call` wrapper.
`t3_thread_send` names no model, so it is allowed only for a `delegate_task` child thread.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "lib"))

import audit_log
import hook_decision
from hook_decision import Verdict

RULE = "guard_delegation.py"
PROVIDER = "pi"
MODEL = "default"
REASON = "Sub-threads and delegates must explicitly use provider 'pi' with model 'default'."
TOOL_PATTERN = re.compile(r"(?:^|[._-])(delegate_task|t3_thread_launch|t3_thread_send|create_threads)$")
WRAPPER_TOOL = "tool_call"
WRAPPER_PATTERN = re.compile(r"(?:^|[._-])tool_call$")
MAX_WRAPPER_DEPTH = 8
UNRESOLVED_WRAPPER_HINT = "Name the wrapped tool explicitly so the call can be checked."
# The fields through which each tool actually selects its provider; a lookalike field the tool
# ignores does not stop it inheriting the caller's provider, so it is not evidence either.
TARGET_PROVIDERS = ("providerInstanceId", "driverKind")
SELECTION_PROVIDERS = ("provider", "instanceId")
DELEGATED_THREAD_PREFIX = "thread:delegated-task:"
HINTS = {
    "delegate_task": (
        "Set target.providerInstanceId to 'pi' (or target.driverKind to 'pi') and target.model to 'default'."
    ),
    "t3_thread_launch": (
        "Set modelSelection.instanceId to 'pi' (or modelSelection.provider to 'pi') "
        "and modelSelection.model to 'default'."
    ),
    "create_threads": (
        "Set every threads element's target.providerInstanceId to 'pi' (or its target.driverKind to 'pi') "
        "and every target.model to 'default'."
    ),
    "t3_thread_send": (
        "Send only to a delegate_task child thread whose threadId starts with 'thread:delegated-task:'."
    ),
}


def decide(payload: dict) -> Verdict:
    """Allow a delegation only when it explicitly selects pi with the default model; allow everything else."""
    tool, values = _call(payload)
    if tool is None:
        return hook_decision.ALLOW
    if tool == WRAPPER_TOOL:
        return hook_decision.deny(f"BLOCKED: {REASON} {UNRESOLVED_WRAPPER_HINT}", tool)
    if _allowed(tool, values):
        return hook_decision.ALLOW
    return hook_decision.deny(f"BLOCKED: {REASON} {HINTS[tool]}", tool)


def _allowed(tool: str, values: object) -> bool:
    if not isinstance(values, dict):
        return False
    if tool == "delegate_task":
        return _target(values.get("target"))
    if tool == "t3_thread_launch":
        return _selection(values.get("modelSelection"))
    if tool == "t3_thread_send":
        return _delegated_child(values.get("threadId"))
    threads = values.get("threads")
    return (
        isinstance(threads, list)
        and bool(threads)
        and all(isinstance(thread, dict) and _target(thread.get("target")) for thread in threads)
    )


def _target(target: object) -> bool:
    """Whether a delegate target selects pi with the default model and names no other provider."""
    if not isinstance(target, dict):
        return False
    named = [target[field] for field in TARGET_PROVIDERS if field in target]
    return bool(named) and all(value == PROVIDER for value in named) and target.get("model") == MODEL


def _selection(selection: object) -> bool:
    """Whether a thread-launch model selection selects pi with the default model and names no other provider."""
    if not isinstance(selection, dict):
        return False
    named = [selection[field] for field in SELECTION_PROVIDERS if field in selection]
    return bool(named) and all(value == PROVIDER for value in named) and selection.get("model") == MODEL


def _delegated_child(thread: object) -> bool:
    """Whether a thread id names a delegate_task child thread rather than an existing user thread."""
    return (
        isinstance(thread, str)
        and thread.startswith(DELEGATED_THREAD_PREFIX)
        and len(thread) > len(DELEGATED_THREAD_PREFIX)
    )


def _call(payload: object) -> tuple[str | None, object]:
    """The canonical delegation tool a payload calls and its arguments, or no tool for any other call.

    A `tool_call` wrapper names the real tool inside its arguments, under `name`, either beside the
    wrapped arguments or further in; the wrapped arguments may also arrive as a JSON text. A wrapper
    that resolves to no concrete tool is returned as `WRAPPER_TOOL`, so the caller refuses it.
    """
    name, values = _named(payload)
    tool = _canonical(name)
    if tool is not None:
        return tool, values
    if not _is_wrapper(name):
        return None, values
    parsed = _parsed(values)
    if not isinstance(parsed, dict):
        return WRAPPER_TOOL, values
    return _wrapped(parsed)


def _named(payload: object) -> tuple[object, object]:
    """A payload's tool name and arguments, in the shared shape or Antigravity's `toolCall` shape."""
    if not isinstance(payload, dict):
        return None, None
    call = payload.get("toolCall")
    if isinstance(call, dict):
        return call.get("name"), call.get("args")
    values = payload.get("tool_input")
    if values is None:
        values = payload.get("args")
    return payload.get("tool_name"), values


def _wrapped(values: dict) -> tuple[str | None, object]:
    """Unwrap `tool_call` layers to the concrete tool they name, within `MAX_WRAPPER_DEPTH` layers.

    Each layer's arguments are decoded with `_parsed` before descending, so a layer nested inside a
    JSON text is seen like any other. A layer naming a concrete non-delegation tool ends the unwrap
    with no tool; a wrapper still unresolved at the depth limit, or whose arguments cannot be
    decoded to the next layer, is returned as `WRAPPER_TOOL` so the caller refuses it.
    """
    current = values
    for _ in range(MAX_WRAPPER_DEPTH):
        name = next(
            (current[field] for field in ("name", "tool_name", "tool") if isinstance(current.get(field), str)),
            None,
        )
        inner = _parsed(_arguments(current))
        tool = _canonical(name)
        if tool is not None:
            return tool, inner
        if name and not _is_wrapper(name):
            return None, inner
        if not isinstance(inner, dict) or inner is current:
            return WRAPPER_TOOL, current
        current = inner
    return WRAPPER_TOOL, current


def _is_wrapper(name: object) -> bool:
    """Whether `name` is the generic `tool_call` wrapper, ignoring an MCP or namespace prefix."""
    return isinstance(name, str) and WRAPPER_PATTERN.search(name) is not None


def _arguments(values: dict) -> object:
    """A wrapper's wrapped arguments: what it carries under `arguments` or `args`, else its own fields."""
    for field in ("arguments", "args", "input"):
        if field in values:
            return values[field]
    return values


def _parsed(values: object) -> object:
    """Decode wrapped arguments sent as a JSON text; undecodable text stays unusable, so it is refused."""
    if not isinstance(values, str):
        return values
    try:
        return json.loads(values)
    except ValueError:
        return values


def _canonical(name: object) -> str | None:
    """The delegation tool `name` calls, ignoring an MCP or namespace prefix; None for any other tool."""
    if not isinstance(name, str):
        return None
    found = TOOL_PATTERN.search(name)
    return found.group(1) if found else None


def check(payload: dict) -> int:
    """Enforce the delegation policy for an already decoded provider payload, recording every denial."""
    verdict = decide(payload)
    if verdict.decision == "deny":
        audit_log.blocked(
            audit_log.Refusal(
                payload.get("tool_name") or "tool_call",
                RULE,
                payload.get("session_id", "") if isinstance(payload, dict) else "",
                payload=payload if isinstance(payload, dict) else None,
                detail=verdict.detail,
            )
        )
    return hook_decision.emit(verdict)


def main(arguments: list[str]) -> int:
    """Run the hook on a JSON payload from stdin and return the process exit status.

    Returns 2, after recording a denial, when stdin is not JSON. Takes no arguments.
    """
    if arguments:
        print("Usage: guard_delegation.py", file=sys.stderr)
        return 1
    try:
        payload = json.load(sys.stdin)
    except ValueError, OSError:
        audit_log.blocked(audit_log.Refusal(WRAPPER_TOOL, RULE))
        print("BLOCKED: failed to parse tool input JSON", file=sys.stderr)
        return 2
    if not isinstance(payload, dict):
        audit_log.blocked(audit_log.Refusal(WRAPPER_TOOL, RULE))
        print("BLOCKED: failed to parse tool input JSON", file=sys.stderr)
        return 2
    return check(payload)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
