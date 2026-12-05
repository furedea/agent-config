"""Fan a provider event payload out to the commands declared in a hook manifest."""

import json
import os
import re
import shlex
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

DEFAULT_TIMEOUT = 60
DECISION_KEYS = {"decision", "action"}
NOTICE_KEYS = {"systemMessage"}


def run(manifest: Path, event: str, payload: dict) -> int:
    """Run every matching command like the native runtimes do.

    A blocking decision never skips later hooks: audit and guard commands still
    observe the call. The first terminal decision wins on stdout, ahead of any
    systemMessage notice; any exit code 2 makes the dispatch itself a hard block.
    """
    blocked = False
    decision = None
    notice = None
    for hook in matching_hooks(groups(manifest, event), str(payload.get("tool_name") or "")):
        outcome = _run_hook(hook, payload)
        if outcome == 2:
            blocked = True
        elif isinstance(outcome, str) and _is_notice(outcome):
            notice = notice or outcome
        elif isinstance(outcome, str):
            decision = decision or outcome
    if blocked:
        return 2
    if output := decision or notice:
        sys.stdout.write(output + "\n")
    return 0


def matching_hooks(groups: list, tool_name: str) -> Iterator[object]:
    """Yield, in manifest order, the hooks of every group whose matcher finds `tool_name`."""
    for group in groups:
        if isinstance(group, dict) and _matches(group.get("matcher"), tool_name):
            yield from group.get("hooks") or []


def groups(manifest: Path, event: str) -> list:
    """The hook groups a manifest declares for `event`; an unreadable manifest declares none."""
    try:
        data = json.loads(manifest.read_text())
    except OSError, ValueError:
        return []
    hooks = data.get("hooks") if isinstance(data, dict) else None
    groups = hooks.get(event) if isinstance(hooks, dict) else None
    return groups if isinstance(groups, list) else []


def _matches(matcher: object, tool_name: str) -> bool:
    if not isinstance(matcher, str) or not matcher:
        return True
    try:
        return re.search(matcher, tool_name) is not None
    except re.error:
        return False


def _run_hook(hook: object, payload: dict) -> int | str | None:
    """Return 2 for a hard block, the decision line, or None to keep dispatching."""
    arguments = argv(hook)
    if arguments is None:
        return None
    try:
        result = subprocess.run(
            arguments,
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            timeout=timeout(hook),
            check=False,
        )
    except OSError, subprocess.SubprocessError:
        return None
    if result.returncode == 2:
        sys.stderr.write(result.stderr)
        return 2
    for line in result.stdout.splitlines():
        if _is_decision(line):
            return line.strip()
    return None


def argv(hook: object) -> list[str] | None:
    """The command's words after expanding environment variables, or None when it names no command."""
    command = hook.get("command") if isinstance(hook, dict) else None
    if not isinstance(command, str) or not command.strip():
        return None
    try:
        return shlex.split(os.path.expandvars(command))
    except ValueError:
        return None


def timeout(hook: object) -> float:
    """The seconds the hook may run, or the default when it sets no usable timeout."""
    value = hook.get("timeout") if isinstance(hook, dict) else None
    if not isinstance(value, int | float | str):
        return float(DEFAULT_TIMEOUT)
    try:
        return float(value)
    except TypeError, ValueError:
        return float(DEFAULT_TIMEOUT)


def _is_decision(line: str) -> bool:
    return bool(_keys(line) & (DECISION_KEYS | NOTICE_KEYS))


def _is_notice(line: str) -> bool:
    """A notice informs the provider without deciding, so any decision outranks it."""
    keys = _keys(line)
    return bool(keys & NOTICE_KEYS) and not keys & DECISION_KEYS


def _keys(line: str) -> set[str]:
    line = line.strip()
    if not line.startswith("{"):
        return set()
    try:
        data = json.loads(line)
    except ValueError:
        return set()
    return set(data) if isinstance(data, dict) else set()
