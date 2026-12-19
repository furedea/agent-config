#!/usr/bin/env -S python3 -IB
"""Refuse the T3 Code MCP tools that `agents/t3_tools.json` denies.

`pi` has no `settings.json` `permissions.deny` and receives the `t3-code` MCP tools from T3 Code,
so the PreToolUse hook enforces the denied list there too, as defense in depth on every provider
that runs PreToolUse hooks. The deployed rule file under `hooks/rules/` mirrors the denied list so
a deployed hook never needs the source checkout. A `tool_call` wrapper is unwrapped, including
JSON-encoded arguments and nested wrappers, and an unresolved wrapper fails closed.
"""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "lib"))

import audit_log
import hook_decision
from hook_decision import Verdict

RULE = "guard_t3_tools.py"
RULE_FILE = "rules/t3_denied_tools.json"
RULE_ENV = "AGENT_T3_DENIED_TOOLS"
REASON = "T3 Code tool is denied for agent lanes by agents/t3_tools.json."
UNRESOLVED_REASON = f"BLOCKED: {REASON} Name the wrapped tool explicitly so the call can be checked."
T3_PREFIXES = (
    "mcp__t3-code__",
    "mcp__t3_code__",
    "mcp__t3-code-direct__",
    "mcp__t3_code_direct__",
    "mcp_t3-code_",
    "mcp_t3_code_",
    "mcp_t3-code-direct_",
    "mcp_t3_code_direct_",
    "t3-code/",
    "t3_code/",
    "t3-code.",
    "t3_code.",
    "t3-code-direct/",
    "t3_code_direct/",
    "t3-code-direct.",
    "t3_code_direct.",
)
MAX_WRAPPER_DEPTH = 8


def decide(payload: dict) -> Verdict:
    """Deny a call that targets a denied T3 tool or an unresolved `tool_call` wrapper."""
    denied = load_denied()
    tool, unresolved = _check(payload, denied)
    if tool is not None:
        return hook_decision.deny(f"BLOCKED: {REASON} Denied tool: {tool}.", tool)
    if unresolved:
        return hook_decision.deny(UNRESOLVED_REASON, "tool_call")
    return hook_decision.ALLOW


def load_denied() -> frozenset[str]:
    """Read the deployed denied tool list, failing closed when the rule file is unreadable or malformed."""
    path = Path(os.environ.get(RULE_ENV, str(ROOT / RULE_FILE)))
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise ValueError(f"invalid T3 tool policy: {path}") from error
    raw = data.get("denied") if isinstance(data, dict) and data.get("version") == 1 else None
    if not isinstance(raw, list):
        raise ValueError(f"invalid T3 tool policy: {path}")
    tools = [tool for tool in raw if isinstance(tool, str) and tool]
    if len(tools) != len(raw) or not tools:
        raise ValueError(f"invalid T3 tool policy: {path}")
    return frozenset(tools)


def _check(payload: object, denied: frozenset[str]) -> tuple[str | None, bool]:
    """Return the denied tool this call targets and whether it is an unresolved wrapper."""
    name, values = _named(payload)
    tool = _denied_name(name, denied)
    if tool is not None:
        return tool, False
    if not _is_wrapper(name):
        return None, False
    parsed = _parsed(values)
    if not isinstance(parsed, dict):
        return None, True
    return _wrapped(parsed, denied)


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


def _wrapped(values: object, denied: frozenset[str]) -> tuple[str | None, bool]:
    """Unwrap `tool_call` layers to the tool they name; fail closed when the name cannot be resolved."""
    current = values
    for _ in range(MAX_WRAPPER_DEPTH):
        if not isinstance(current, dict):
            return None, True
        name = next(
            (current[field] for field in ("name", "tool_name", "tool") if isinstance(current.get(field), str)),
            None,
        )
        tool = _denied_name(name, denied)
        if tool is not None:
            return tool, False
        if name and not _is_wrapper(name):
            return None, False
        inner = _parsed(_arguments(current))
        if not isinstance(inner, dict) or inner is current:
            return None, True
        current = inner
    return None, True


def _strip_t3_prefix(name: str) -> str | None:
    """The bare T3 tool name when `name` is unprefixed or in a `t3-code` namespace; None for other servers."""
    for prefix in T3_PREFIXES:
        if name.startswith(prefix):
            return name.removeprefix(prefix)
    if any(sep in name for sep in ("/", ".", "__")) or name.startswith("mcp_"):
        return None
    return name


def _is_wrapper(name: object) -> bool:
    """Whether `name` is the T3 `tool_call` wrapper (bare or under a `t3-code` MCP prefix)."""
    return isinstance(name, str) and _strip_t3_prefix(name) == "tool_call"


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
    except ValueError, RecursionError:
        return values


def _denied_name(name: object, denied: frozenset[str]) -> str | None:
    """The denied T3 tool `name` calls (bare or under a `t3-code` prefix); None for any other tool."""
    if not isinstance(name, str):
        return None
    bare = _strip_t3_prefix(name)
    return bare if bare in denied else None


def check(payload: dict) -> int:
    """Enforce the denied T3 tool policy for an already decoded provider payload, recording every denial."""
    try:
        verdict = decide(payload)
    except (OSError, ValueError, RecursionError) as error:
        verdict = hook_decision.deny(f"BLOCKED: unreadable T3 tool policy: {error}", "policy")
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
        print("Usage: guard_t3_tools.py", file=sys.stderr)
        return 1
    try:
        payload = json.load(sys.stdin)
    except ValueError, OSError, RecursionError:
        audit_log.blocked(audit_log.Refusal("tool_call", RULE))
        print("BLOCKED: failed to parse tool input JSON", file=sys.stderr)
        return 2
    if not isinstance(payload, dict):
        audit_log.blocked(audit_log.Refusal("tool_call", RULE))
        print("BLOCKED: failed to parse tool input JSON", file=sys.stderr)
        return 2
    return check(payload)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
