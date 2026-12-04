#!/usr/bin/env -S python3 -IB
"""Run a provider's PreToolUse hooks for one tool call in this single process.

`rules/pre_tool_use.json` declares, per provider, the hook groups the provider used to start one process each,
in the order and with the matchers they had. Each hook still reads the provider's payload and answers in the
provider's contract; this entry point only runs the matching ones in turn and keeps the strictest answer.
"""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "lib"))

import hook_chain
import hook_dispatch

MANIFEST = ROOT / "rules/pre_tool_use.json"
# The prefix agent-harness rewrites to the harness root in the commands it renders.
HOME_PREFIX = "$HOME/"
# The providers give the dispatcher 60 seconds; the hooks get less, so a slow one denies instead of being killed.
BUDGET_SECONDS = 50.0


def main(arguments: list[str]) -> int:
    """Run the hooks declared for the provider named by the single argument on the payload from stdin.

    Returns 2, which refuses the call, after printing usage for a missing or unknown provider, when the declaration
    cannot be read, or when running the hooks fails, so a broken installation never lets a call through. Otherwise
    the status is the combined answer's.
    """
    try:
        providers = _providers(MANIFEST)
    except (OSError, ValueError) as error:
        print(f"BLOCKED: unreadable PreToolUse hook declaration {MANIFEST}: {error}", file=sys.stderr)
        return 2
    if len(arguments) != 1 or arguments[0] not in providers:
        print(f"BLOCKED: usage: pre_tool_use.py <{'|'.join(sorted(providers))}>", file=sys.stderr)
        return 2
    try:
        payload = sys.stdin.read()
        hooks = [_rooted(hook) for hook in hook_dispatch.matching_hooks(providers[arguments[0]], tool_name(payload))]
        outcome = hook_chain.run(hooks, payload, BUDGET_SECONDS)
    except Exception as error:
        print(f"BLOCKED: {type(error).__name__}: {error}", file=sys.stderr)
        return 2
    return hook_chain.emit(outcome)


def tool_name(payload: str) -> str:
    """The tool a provider payload names: `tool_name`, or Antigravity's `toolCall.name`; empty when unreadable."""
    try:
        data = json.loads(payload)
    except ValueError:
        return ""
    if not isinstance(data, dict):
        return ""
    call = data.get("toolCall")
    name = data.get("tool_name") or (call.get("name") if isinstance(call, dict) else "")
    return name if isinstance(name, str) else ""


def _rooted(hook: object) -> object:
    """Point a declared `$HOME/` path at the harness root, as agent-harness does for the commands it renders.

    An install with a runtime root names it in AGENT_HARNESS_ROOT; without one the hooks live under the home directory.
    """
    if not isinstance(hook, dict) or not isinstance(command := hook.get("command"), str):
        return hook
    root = os.environ.get("AGENT_HARNESS_ROOT") or str(Path.home())
    return hook | {"command": command.replace(HOME_PREFIX, root.rstrip("/") + "/")}


def _providers(manifest: Path) -> dict[str, list]:
    data = json.loads(manifest.read_text())
    providers = data.get("providers") if isinstance(data, dict) and data.get("version") == 1 else None
    if not isinstance(providers, dict) or not all(isinstance(groups, list) for groups in providers.values()):
        raise ValueError("expected version 1 with a list of hook groups per provider")
    return providers


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
