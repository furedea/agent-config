#!/usr/bin/env -S python3 -IB
"""Adapt normalized quality diagnostics to the provider hook contract."""

import json
import sys
import time
from collections.abc import Callable
from pathlib import Path

SCRIPT = Path(__file__).resolve()
sys.path.insert(0, str(SCRIPT.parent))
sys.path.insert(0, str(SCRIPT.parent / "lib"))

import audit_log
from feedback_budget import Timing
from lib import formatter_policy, hook_input, lint_engine, process_runner, static_rule_scan

EXTENSIONS = hook_input.EXTENSIONS
LANGUAGES = frozenset(EXTENSIONS.values())
EDIT_TOOLS = hook_input.EDIT_TOOLS
Step = formatter_policy.Step
ProcessResult = process_runner.ProcessResult
FORMATTED_OUTPUT_LIMIT_BYTES = process_runner.FORMATTED_OUTPUT_LIMIT_BYTES
PROCESS_OUTPUT_LIMIT_BYTES = process_runner.PROCESS_OUTPUT_LIMIT_BYTES
STEP_TIMEOUT_SECONDS = process_runner.STEP_TIMEOUT_SECONDS
NOTIFICATION_LIMIT_BYTES = 16 * 1024
MAX_DIAGNOSTICS = 16
TRUNCATION_MARKER = "\n[diagnostics truncated]"
FIX_INSTRUCTION = (
    "Fix the code as shown. Do not move or split the code to avoid the rule; if a real exception is needed, "
    "add a suppression comment, which is reviewed."
)
Report = static_rule_scan.Report


project_root = formatter_policy.project_root
project_files = formatter_policy.project_files
toml_data = formatter_policy.toml_data
dependency_names = formatter_policy.dependency_names
python_tools = formatter_policy.python_tools
policy_step = formatter_policy.policy_step
plan = formatter_policy.plan
run_process = process_runner.run_process
run_step = lint_engine.run_step
check_file = lint_engine.check_file
replace_formatted_file = lint_engine.replace_formatted_file
target_paths = hook_input.target_paths


def context(message: str) -> dict[str, object]:
    """Encode one provider-compatible PostToolUse context object."""
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": message}}


def block(message: str) -> dict[str, object]:
    """Encode the provider-compatible PostToolUse decision that makes the agent fix the findings first."""
    return {"decision": "block", "reason": message}


def timed_diagnostics(payload: dict, kind: str | None = None) -> Report:
    """Compute the diagnostics and record how long that made the agent wait.

    The time covers the hook's own work, not the interpreter's start-up. An edit with no supported file is not
    recorded: nothing ran.
    """
    started = time.monotonic()
    targets = _targets(payload, kind)
    report = _target_diagnostics(targets)
    if targets:
        audit_log.timed(Timing.post_tool_use(time.monotonic() - started, files=len(targets)), payload)
    return report


def diagnostics(payload: dict, kind: str | None = None) -> Report:
    """Normalize a provider payload, run the shared lint engine, then report ast-grep rule findings.

    Linter diagnostics are advice. The rules scan the files after formatting, so their line numbers match what
    the agent now sees.
    """
    return _target_diagnostics(_targets(payload, kind))


def _targets(payload: dict, kind: str | None) -> tuple[lint_engine.LintTarget, ...]:
    if not isinstance(payload, dict):
        raise TypeError("cannot compute diagnostics: hook payload must be an object")
    return lint_engine.supported_targets(target_paths(payload), EXTENSIONS, kind)


def _target_diagnostics(targets: tuple[lint_engine.LintTarget, ...]) -> Report:
    lint = Report(advice=lint_engine.diagnostics(targets, check_file))
    return lint + static_rule_scan.diagnostics(target.path for target in targets)


def emit(
    report: Report,
    encode: Callable[[str], dict[str, object]] = context,
    encode_block: Callable[[str], dict[str, object]] = block,
) -> None:
    """Write one structured notification for all diagnostics, a block when any is an error, or remain silent.

    A block lists the errors, then the fix instruction once, then any advice, all within one size limit; the
    advice gets what the errors and the instruction leave, so truncation never drops the instruction.
    """
    if report.errors:
        instruction = f"\n\n{FIX_INSTRUCTION}"
        reason = bounded(report.errors, NOTIFICATION_LIMIT_BYTES - len(instruction.encode())) + instruction
        remaining = NOTIFICATION_LIMIT_BYTES - len(reason.encode()) - len(b"\n\n")
        if report.advice and remaining > len(TRUNCATION_MARKER.encode()):
            reason += f"\n\n{bounded(report.advice, remaining)}"
        print(json.dumps(encode_block(reason), ensure_ascii=False))
    elif report.advice:
        print(json.dumps(encode(bounded(report.advice)), ensure_ascii=False))


def bounded(messages: tuple[str, ...], limit_bytes: int = NOTIFICATION_LIMIT_BYTES) -> str:
    """Join diagnostics within the count and byte limits, keeping a notice of what was cut."""
    selected = list(messages[:MAX_DIAGNOSTICS])
    if len(messages) > MAX_DIAGNOSTICS:
        selected.append(f"[diagnostics truncated: {len(messages) - MAX_DIAGNOSTICS} more]")
    message = "\n\n".join(selected)
    marker = TRUNCATION_MARKER
    encoded = message.encode()
    if len(encoded) <= limit_bytes:
        return message
    budget = limit_bytes - len(marker.encode())
    head = budget // 2
    tail = budget - head
    return encoded[:head].decode(errors="ignore") + marker + encoded[-tail:].decode(errors="ignore")


def main(arguments: list[str]) -> int:
    """Run the dispatcher, with an optional language filter kept for direct compatibility."""
    if len(arguments) > 1 or any(value in {"--help", "-h"} for value in arguments):
        print("Usage: lint_format.py [language]", file=sys.stderr)
        return 1
    kind = arguments[0] if arguments else None
    if kind is not None and kind not in LANGUAGES:
        print("Usage: lint_format.py [language]", file=sys.stderr)
        return 1
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            raise TypeError("hook payload must be an object")
        if kind is not None and (missing := missing_file(payload)) is not None:
            print(f"File not found: {missing}", file=sys.stderr)
            return 1
        emit(timed_diagnostics(payload, kind))
    except (ValueError, TypeError, OSError, RuntimeError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


def missing_file(payload: dict) -> str | None:
    """Return the named file_path when it does not resolve to an existing file."""
    values = payload.get("tool_input") or {}
    if not isinstance(values, dict) or not isinstance(values.get("file_path"), str):
        return None
    paths = target_paths(payload)
    if paths and paths[0].is_file():
        return None
    return values["file_path"]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
