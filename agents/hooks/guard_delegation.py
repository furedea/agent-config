#!/usr/bin/env -S python3 -IB
"""Refuse a T3 sub-thread or delegate that does not name an approved worker, model, and effort.

An omitted provider or model inherits the caller's, so only one of the approved recipients lets
`delegate_task`, `t3_thread_launch`, or `create_threads` through: `pi` with model `default`, `codex`
with the model and reasoning effort of the write-protected managed Codex config, `claudeAgent` with
`claude-opus-5-5` and effort `high`, or `antigravity` with `gemini-4-neon` and thought level `high`.
Each option may arrive as a dict or as the id/value list the MCP tools also accept. The tool may be
named directly, with an MCP prefix, or through a `tool_call` wrapper. `t3_thread_send` names no model,
so it is allowed only for a `delegate_task` child thread.
"""

import json
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "lib"))

import audit_log
import hook_decision
from hook_decision import Verdict

RULE = "guard_delegation.py"
REASON = "Sub-threads and delegates must name an approved worker, its model, and its reasoning effort."
# The managed Codex config is write-protected for every provider, so an agent cannot widen what the
# guard accepts by editing it; the constants keep the hook working in a test or on a fresh host.
CODEX_CONFIG = Path.home() / ".codex" / "config.toml"
CODEX_MODEL = "gpt-6.3-astra"
CODEX_EFFORT = "xhigh"
SEND_HINT = "Send only to a delegate_task child thread whose threadId starts with 'thread:delegated-task:'."
WORKER_HINT = (
    "Name one approved worker: 'pi' with model 'default'; 'codex' with model {model} and reasoningEffort "
    "'{effort}'; 'claudeAgent' with model 'claude-opus-5-5' and effort 'high'; or 'antigravity' with model "
    "'gemini-4-neon' and thought_level 'high'."
)
TARGET_HINT = "Set target.providerInstanceId to the worker and target.model to its model."
SELECTION_HINT = "Set modelSelection.instanceId to the worker and modelSelection.model to its model."
THREADS_HINT = "Name the worker and model in every threads element's target."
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


@dataclass(frozen=True, slots=True)
class Worker:
    """An approved recipient: its provider, model, and the one option that carries its reasoning effort.

    `pi` runs its own default model, so it names no option and needs none.
    """

    provider: str
    model: str
    option: str = ""
    value: str = ""


def decide(payload: dict) -> Verdict:
    """Allow a delegation only when it names an approved worker; allow every other call."""
    tool, values = _call(payload)
    if tool is None:
        return hook_decision.ALLOW
    if tool == WRAPPER_TOOL:
        return hook_decision.deny(f"BLOCKED: {REASON} {UNRESOLVED_WRAPPER_HINT}", tool)
    if _allowed(tool, values):
        return hook_decision.ALLOW
    return hook_decision.deny(f"BLOCKED: {REASON} {_hint(tool)}", tool)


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


def _hint(tool: str) -> str:
    """The guidance a refusal returns: every approved worker and the fields the refused tool reads."""
    if tool == "t3_thread_send":
        return SEND_HINT
    model, effort = _codex_defaults()
    workers = WORKER_HINT.format(model=model, effort=effort)
    fields = {"delegate_task": TARGET_HINT, "t3_thread_launch": SELECTION_HINT}.get(tool, THREADS_HINT)
    return f"{workers} {fields}"


def _target(target: object) -> bool:
    """Whether a delegate target names one approved worker with its model and effort."""
    return _names_worker(target, TARGET_PROVIDERS)


def _selection(selection: object) -> bool:
    """Whether a thread-launch model selection names one approved worker with its model and effort."""
    return _names_worker(selection, SELECTION_PROVIDERS)


def _names_worker(selection: object, fields: tuple[str, str]) -> bool:
    """Whether `selection` names exactly one provider through `fields`, and it is an approved worker."""
    if not isinstance(selection, dict):
        return False
    named = [selection[field] for field in fields if field in selection]
    if not named or any(value != named[0] for value in named):
        return False
    worker = _worker(named[0])
    return worker is not None and _accepts(worker, selection.get("model"), selection.get("options"))


def _worker(provider: object) -> Worker | None:
    """The approved worker for `provider`, or None when the provider names none."""
    return next((worker for worker in _workers() if worker.provider == provider), None)


def _workers() -> tuple[Worker, ...]:
    """Every approved recipient, with the Codex model and effort read from its managed config."""
    model, effort = _codex_defaults()
    return (
        Worker("pi", "default"),
        Worker("codex", model, "reasoningEffort", effort),
        Worker("claudeAgent", "claude-opus-5-5", "effort", "high"),
        Worker("antigravity", "gemini-4-neon", "thought_level", "high"),
    )


def _accepts(worker: Worker, model: object, options: object) -> bool:
    """Whether the model is the worker's and, when the worker names one, the effort option matches."""
    if model != worker.model:
        return False
    return not worker.option or _option(options, worker.option) == worker.value


def _option(options: object, name: str) -> object:
    """The value `options` gives the option `name`, in either form an MCP tool accepts.

    A dict names each option once. A list holds `{"id": ..., "value": ...}` entries; a repeated id is
    ambiguous, so it matches nothing.
    """
    if isinstance(options, dict):
        return options.get(name)
    if isinstance(options, list):
        values = [item.get("value") for item in options if isinstance(item, dict) and item.get("id") == name]
        return values[0] if len(values) == 1 else None
    return None


def _codex_defaults() -> tuple[str, str]:
    """The managed Codex model and reasoning effort, or the bundled defaults when its config is unreadable."""
    try:
        config = tomllib.loads(CODEX_CONFIG.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return CODEX_MODEL, CODEX_EFFORT
    return _text(config.get("model")) or CODEX_MODEL, _text(config.get("model_reasoning_effort")) or CODEX_EFFORT


def _text(value: object) -> str:
    """`value` when it is a string, else the empty string, so a non-string falls back to the default."""
    return value if isinstance(value, str) else ""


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
