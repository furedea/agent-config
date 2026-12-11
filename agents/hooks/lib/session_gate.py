"""Verify session changes and replace each check's latest receipt atomically."""

import hashlib
import json
import os
import shlex
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

import audit_log
import check_selection
import model_rules_gate
from check_execution import Status, execute
from feedback_budget import Timing
from pytest_marker_expression import MARKER_OPTION
from session_snapshot import Snapshot, capture
from session_store import SessionRecord, StateError, prune

HOOK_ROOT = Path(__file__).resolve().parent.parent
GATE_BUDGET_SECONDS = 540
# The Stop timeout in agents/hooks.json, and what is kept back from it for lock waits and output.
STOP_TIMEOUT_SECONDS = 600
STOP_MARGIN_SECONDS = 20
# The phase names a Stop timing row breaks its wait into; `model_lint` is measured in `stop`, after verification.
PURE_TESTS_PHASE = "pure_tests"
STATEFUL_TESTS_PHASE = "stateful_tests"
TESTS_PHASE = "tests"
MODEL_LINT_PHASE = "model_lint"


@dataclass(frozen=True, slots=True)
class VerificationRun:
    """One gate pass: the session, its saved results, and when the pass started."""

    record: SessionRecord
    state: dict
    force: bool
    started: float

    def current_receipt(self, inputs: str, invocation: check_selection.Invocation) -> tuple[str, dict, bool | None]:
        """Reuse a valid receipt or execute the check; the flag is None when nothing ran.

        A missing-tool or dev-shell-entry-failure receipt is never reused (see Status.retried): its cause may clear
        by itself, so each pass tries again. A real failure still blocks every time, and a pass replaces it.
        """
        check_id, identity, previous, reusable = receipt_state(self.state, inputs, invocation)
        if not self.force and reusable and not Status(previous["status"]).retried:
            return check_id, previous, None
        budget = min(_check_budget(), max(0.01, GATE_BUDGET_SECONDS - (time.monotonic() - self.started)))
        result = execute(invocation, self.record.root, budget)
        receipt = {
            "input": identity,
            "status": str(result.status),
            "summary": _bounded_summary(result.summary),
            "scope": invocation.scope,
        }
        if result.failed:
            log = f"cwd: {self.record.root}\ncommand: {shlex.join(invocation.arguments)}\n\n{result.output}"
            receipt["log"] = str(self.record.write_log(check_id, log))
        return check_id, receipt, result.failed

    def configuration_failure(self, identity: str, error: str) -> dict[str, str]:
        """Record an invalid test configuration; only its first occurrence blocks, repeats just notify."""
        failure = hashlib.sha256((identity + error).encode()).hexdigest()
        repeated = self.state.get("configuration_failure") == failure
        self.state["configuration_failure"] = failure
        self.record.save_results(self.state)
        return _notification(f"Verification unresolved · invalid test configuration\n{error}", block=not repeated)


@dataclass(frozen=True, slots=True)
class _GateOutcome:
    """One gate pass and, when it executed checks, the timing its audit row records."""

    result: dict[str, str]
    timing: Timing | None
    session_id: object


def stop(record: SessionRecord, *, stop_hook_active: bool = False) -> dict[str, str]:
    """Verify at Stop, then run the model rules unless verification blocks first.

    The model rules share the verification's one rule: findings on inputs not judged before block once, and the same
    inputs never block again. `stop_hook_active` means the agent already continued because of a Stop block, so
    findings are reported without blocking again. The model rules get only the time the hook has left, so that
    verification and model rules together stay inside the provider's Stop timeout.

    The pass writes at most one timing row, under the same condition as before (verification executed checks): its
    `seconds` stays the verification wait measured during the pass, and its `phases` break that wait down and add
    this Stop's model rules wait as `model_lint`, so the model rules' share of the Stop is readable from the row.
    """
    started = time.monotonic()
    outcome = _run_gate(record)
    result = outcome.result
    if result.get("decision") == "block":
        _record_outcome(record, outcome)
        return result
    left = STOP_TIMEOUT_SECONDS - STOP_MARGIN_SECONDS - (time.monotonic() - started)
    model_started = time.monotonic()
    with record.lock(unbounded=True):
        advice = model_rules_gate.advise(
            record, stop_hook_active=stop_hook_active, budget_seconds=min(model_rules_gate.BUDGET_SECONDS, left)
        )
    _record_outcome(record, outcome, model_seconds=time.monotonic() - model_started)
    if advice.blocking:
        reason = [text for text in (result.get("systemMessage"), advice.reason) if text]
        return {"decision": "block", "reason": "\n".join(reason)}
    messages = [text for text in (result.get("systemMessage"), advice.message) if text]
    return {"systemMessage": "\n".join(messages)}


def gate(record: SessionRecord, *, force: bool = False) -> dict[str, str]:
    """Serialize Stop and verify calls so concurrent delivery cannot run a check twice."""
    outcome = _run_gate(record, force=force)
    _record_outcome(record, outcome)
    return outcome.result


def _run_gate(record: SessionRecord, *, force: bool = False) -> _GateOutcome:
    """Run one gate pass under its lock without writing its timing row; the caller decides what the row carries."""
    with record.lock(unbounded=True):
        record.touch()
        outcome = _verify(record, force=force)
    prune()
    return outcome


def _verify(record: SessionRecord, *, force: bool) -> _GateOutcome:
    started = time.monotonic()
    current = capture(record.root)
    state = record.results()
    session_id = state.get("session_id")
    run = VerificationRun(record, state, force, started)
    try:
        invocations, skip_reason = selected_checks(record, current, state)
    except (OSError, ValueError, TypeError) as error:
        return _GateOutcome(run.configuration_failure(current.digest, str(error)), None, session_id)
    if not invocations:
        return _GateOutcome(_save_skip(record, state, skip_reason), None, session_id)
    receipts: dict[str, dict] = {}
    phases: dict[str, float] = {}
    lines: list[str] = []
    failed = new_failure = executed = passed = missing = False
    inputs = verification_inputs(current)
    for invocation in invocations:
        check_started = time.monotonic()
        check_id, receipt, failed_now = run.current_receipt(inputs, invocation)
        if failed_now is not None:
            executed = True
            new_failure |= failed_now
            phase = _phase_name(invocation)
            phases[phase] = phases.get(phase, 0.0) + (time.monotonic() - check_started)
        receipts[check_id] = receipt
        passed |= receipt["status"] == Status.PASSED
        failed |= Status(receipt["status"]).failing
        missing |= receipt["status"] == Status.MISSING_TOOL
        lines.append(receipt["summary"])
        if log := receipt.get("log"):
            lines.append(f"Details: {log}" if Path(log).is_file() else "Details: unavailable (expired)")
    timing = Timing.stop(time.monotonic() - started, phases) if executed else None
    if capture(record.root).digest != current.digest or verification_inputs(current) != inputs:
        state["checks"] = {}
        record.save_results(state)
        return _GateOutcome(
            {
                "decision": "block",
                "reason": "Verification unresolved · inputs changed during verification; retry required",
            },
            timing,
            session_id,
        )
    state.update(checks=receipts, revalidate_all=False)
    state.pop("configuration_failure", None)
    record.save_results(state)
    if failed:
        message = "Verification failed" if new_failure else "Verification unresolved · unchanged; not rerun"
        return _GateOutcome(_notification("\n".join([message, *lines]), block=new_failure), timing, session_id)
    if missing:
        unavailable = {
            "systemMessage": "\n".join(["Verification unavailable · a required tool was not found", *lines])
        }
        return _GateOutcome(unavailable, timing, session_id)
    outcome = "passed" if passed else "skipped"
    message = (
        f"Verification {outcome} · total {time.monotonic() - started:.1f}s"
        if executed
        else f"Verification reused · {outcome} · unchanged"
    )
    return _GateOutcome({"systemMessage": "\n".join([message, *lines])}, timing, session_id)


def selected_checks(
    record: SessionRecord, current: Snapshot, state: dict
) -> tuple[list[check_selection.Invocation], str]:
    """Select the same scope for observation and execution without starting checks."""
    full = state.get("revalidate_all", False)
    changed = tuple(path for path, _ in current.entries) if full else record.baseline.changed_paths(current)
    if not changed and not full:
        return [], "no changes since session registration"
    rules = check_selection.load_defaults(HOOK_ROOT / "rules/related_test_defaults.json")
    invocations, errors = check_selection.language_plan(record.root, rules, changed)
    if errors:
        raise StateError("\n".join(errors))
    return invocations, "no related test runner matched changed paths" if not invocations else ""


def receipt_state(state: dict, inputs: str, invocation: check_selection.Invocation) -> tuple[str, str, dict, bool]:
    """Use one fingerprint and receipt validation contract for status and verify."""
    check_id = hashlib.sha256(json.dumps(invocation.arguments).encode()).hexdigest()
    identity = _check_identity(inputs, invocation)
    previous = state["checks"].get(check_id)
    reusable = _valid_receipt(previous, identity)
    return check_id, identity, previous or {}, reusable


def status(record: SessionRecord) -> dict:
    """Observe receipts and applicability without writes, expiry renewal, or check execution."""
    state = record.results()
    for receipt in state["checks"].values():
        _valid_receipt(receipt, "")
    rows = {
        key: {
            "id": key,
            "status": receipt["status"],
            "scope": receipt.get("scope"),
            "summary": _bounded_summary(receipt["summary"]),
            "applicability": "unknown",
        }
        for key, receipt in state["checks"].items()
    }
    result = {"worktree": str(record.root), "state": "unknown", "checks": []}
    try:
        current = capture(record.root)
        invocations, skip_reason = selected_checks(record, current, state)
        inputs = verification_inputs(current)
        for row in rows.values():
            row["applicability"] = "not_applicable"
        selected = []
        for invocation in invocations:
            check_id, _, previous, reusable = receipt_state(state, inputs, invocation)
            row = {
                "id": check_id,
                "status": previous.get("status", "not_run"),
                "scope": invocation.scope,
                "summary": _bounded_summary(previous.get("summary", "")),
                "applicability": "current" if reusable else "stale" if previous else "not_run",
            }
            rows[check_id] = row
            selected.append(row)
        result["state"] = _current_status(selected)
        if skip_reason:
            result["reason"] = skip_reason
        if capture(record.root).digest != current.digest or verification_inputs(current) != inputs:
            raise StateError("Inputs changed during status observation")
        if record.results() != state:
            raise StateError("Verification results changed during status observation")
    except (OSError, ValueError, TypeError) as error:
        result.update(state="unknown", reason=str(error))
        for row in rows.values():
            row["applicability"] = "unknown"
    result["checks"] = list(rows.values())
    return result


def _current_status(rows: list[dict]) -> str:
    if not rows:
        return "not_applicable"
    for applicability in ("stale", "not_run"):
        if any(row["applicability"] == applicability for row in rows):
            return applicability
    if any(Status(row["status"]).failing for row in rows):
        return "failed"
    if any(row["status"] == Status.MISSING_TOOL for row in rows):
        return "unavailable"
    return "passed" if any(row["status"] == Status.PASSED for row in rows) else "skipped"


def _record_outcome(record: SessionRecord, outcome: _GateOutcome, model_seconds: float | None = None) -> None:
    """Write the one timing row of a pass that executed checks, adding the model rules wait when this Stop ran them.

    `seconds` keeps the verification wait measured during the pass; the model rules wait is recorded only as the
    `model_lint` phase beside it, so the row's total fields keep the meaning they had before phases existed.
    """
    if outcome.timing is None:
        return
    phases = dict(outcome.timing.phases)
    if model_seconds is not None:
        phases[MODEL_LINT_PHASE] = phases.get(MODEL_LINT_PHASE, 0.0) + model_seconds
    timing = Timing.stop(outcome.timing.seconds, phases)
    audit_log.timed(timing, {"session_id": outcome.session_id, "cwd": str(record.root)}, record.provider)


def _phase_name(invocation: check_selection.Invocation) -> str:
    """Name the phase an executed check belongs to, splitting the pytest suites by the marker they ran with.

    Everything else verification ran, selected pytest files included, is the one `tests` phase: its invocations do
    not split a pure suite from stateful tests, so no finer name would be true of what ran.
    """
    if invocation.label == "pytest":
        marker = _marker_expression(invocation.arguments)
        if marker is not None and "not stateful" in marker:
            return PURE_TESTS_PHASE
        if marker is not None and "stateful" in marker:
            return STATEFUL_TESTS_PHASE
    return TESTS_PHASE


def _marker_expression(arguments: tuple[str, ...]) -> str | None:
    """Return the marker expression of the last `-m` option, mirroring how pytest keeps only the last one."""
    expression: str | None = None
    for index, argument in enumerate(arguments):
        if argument == MARKER_OPTION and index + 1 < len(arguments):
            expression = arguments[index + 1]
    return expression


def _save_skip(record: SessionRecord, state: dict, reason: str) -> dict[str, str]:
    state.update(checks={}, revalidate_all=False)
    state.pop("configuration_failure", None)
    record.save_results(state)
    return {"systemMessage": f"Verification skipped · {reason}"}


def _bounded_summary(summary: str) -> str:
    if len(summary) <= 2048:
        return summary
    return summary[:1000] + "\n[summary truncated]\n" + summary[-1000:]


def _valid_receipt(value: object, identity: str) -> bool:
    if value is None:
        return False
    if (
        not isinstance(value, dict)
        or value.get("status") not in set(Status)
        or not isinstance(value.get("summary"), str)
    ):
        raise StateError("Malformed check receipt; verification cannot be reused")
    return value.get("input") == identity


def unresolved(record: SessionRecord) -> bool:
    """Tell whether the session still owes verification.

    That holds after a configuration failure, while revalidation is pending, or with any non-passing receipt.
    """
    state = record.results()
    return bool(state.get("configuration_failure") or state.get("revalidate_all")) or any(
        receipt.get("status") not in {Status.PASSED, Status.SKIPPED} for receipt in state["checks"].values()
    )


def verification_inputs(snapshot: Snapshot) -> str:
    """Include test configuration, hook implementation, and execution environment."""
    digest = hashlib.sha256(snapshot.digest.encode())
    for path in sorted(HOOK_ROOT.rglob("*")):
        if path.is_file() and path.suffix in {".py", ".json"}:
            digest.update(os.fsencode(path.relative_to(HOOK_ROOT)))
            digest.update(path.read_bytes())
    environment = {
        key: value
        for key, value in os.environ.items()
        if key
        in {
            "PATH",
            "VIRTUAL_ENV",
            "UV_PROJECT_ENVIRONMENT",
            "PYTEST_ADDOPTS",
            "RUSTFLAGS",
            "CARGO_BUILD_TARGET",
            "NODE_OPTIONS",
        }
        or key.startswith("RUN_RELATED_TESTS_")
    }
    digest.update(json.dumps(environment, sort_keys=True).encode())
    return digest.hexdigest()


def _check_identity(inputs: str, invocation: check_selection.Invocation) -> str:
    executable = shutil.which(invocation.arguments[0])
    metadata = None
    if executable:
        path = Path(executable).resolve()
        stat = path.stat()
        metadata = (str(path), stat.st_mtime_ns, stat.st_size)
    return hashlib.sha256(json.dumps((inputs, invocation.arguments, metadata)).encode()).hexdigest()


def _check_budget() -> float:
    value = float(os.environ.get("RUN_RELATED_TESTS_TIMEOUT_SECONDS", "300"))
    if not 0 < value <= GATE_BUDGET_SECONDS:
        raise StateError(f"Test timeout must be between 0 and {GATE_BUDGET_SECONDS} seconds")
    return value


def _notification(message: str, *, block: bool) -> dict[str, str]:
    return {"decision": "block", "reason": message} if block else {"systemMessage": message}
