"""Run one tool call's PreToolUse hooks in this process and answer as the strictest of them.

The providers used to start every hook as its own process and combine the answers themselves. Running the
hooks here keeps each hook's own output contract, shares the process-local shfmt and grep results between
them, and stops at the first denial, since nothing a later hook says can lift it.
"""

import io
import json
import math
import os
import runpy
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Generator, Iterable, Iterator, Sequence
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal, Self

import hook_dispatch

Decision = Literal["allow", "ask", "deny"]
DENIALS = frozenset({"block", "deny"})
REVIEWS = frozenset({"ask", "force_ask"})
DECISION_KEYS = ("decision", "action")
# The shebang every hook of this harness starts with; only such a script runs in this process, because another
# interpreter, its flags, or the script's own directory on the import path may be what a custom hook relies on.
MANAGED_SHEBANG = "#!/usr/bin/env -S python3 -IB"
ANSWER_KEYS = frozenset({*DECISION_KEYS, "systemMessage", "hookSpecificOutput"})


class HookTimeoutError(Exception):
    """A hook ran past the seconds it was given."""


@dataclass(frozen=True, slots=True)
class Outcome:
    """What one hook process reported: its exit status and everything it wrote."""

    status: int
    stdout: str
    stderr: str

    @property
    def decision(self) -> Decision:
        """Read the verdict the provider would take from this output.

        Exit status 2 and a JSON deny or block refuse; a JSON ask or force_ask asks. Any other non-zero status is a
        hook that failed, which refuses too, so a broken guard never lets a call through.
        """
        if self.status != 0:
            return "deny"
        answer = self.answer
        specific = answer.get("hookSpecificOutput")
        values = {answer.get(key) for key in DECISION_KEYS}
        values.add(specific.get("permissionDecision") if isinstance(specific, dict) else None)
        if values & DENIALS:
            return "deny"
        return "ask" if values & REVIEWS else "allow"

    @property
    def answer(self) -> dict:
        """The JSON object the hook answered with, or an empty one when it printed none.

        Output that is not one JSON document answers with its first line holding a decision or notice, as the
        per-process dispatch read it, so diagnostics printed before a decision do not hide it.
        """
        whole = _object(self.stdout)
        if whole is not None or not self.stdout.strip():
            return whole or {}
        lines = (_object(line) for line in self.stdout.splitlines())
        return next((line for line in lines if line is not None and line.keys() & ANSWER_KEYS), {})

    @property
    def answered(self) -> Self:
        """This outcome with stdout reduced to its answer when the hook printed more than one JSON document."""
        if _object(self.stdout) is not None or not self.stdout.strip():
            return self
        answer = self.answer
        return replace(self, stdout=_line(answer) if answer else "")


def run(hooks: Iterable[object], payload: str, budget: float = math.inf) -> Outcome:
    """Run `hooks` (manifest hook entries) in order on `payload` and answer for all of them.

    `budget` bounds the seconds all hooks may take together; a hook still running when it ends denies, so the
    chain answers before the provider gives up on the whole process.
    """
    return combine(_outcomes(hooks, payload, budget))


def combine(outcomes: Iterable[Outcome]) -> Outcome:
    """Answer with the first denial, else the first review beside the others' notices, else the merged notices.

    `outcomes` is consumed lazily, so the hooks after a denial never run.
    """
    review: Outcome | None = None
    answers: list[dict] = []
    for outcome in outcomes:
        decision = outcome.decision
        if decision == "deny":
            return outcome.answered if outcome.status in {0, 2} else _failure(outcome)
        if decision == "ask" and review is None:
            review = outcome
        else:
            answers.append(outcome.answer)
    if review is not None:
        answers.insert(0, review.answer)
    merged = _merged(answers)
    return Outcome(0, _line(merged) if merged else "", review.stderr if review else "")


def run_hook(argv: Sequence[str], payload: str, timeout: float) -> Outcome:
    """Run one hook command on `payload`; a managed hook script runs in this process, anything else as a process.

    A hook still running after `timeout` seconds denies.
    """
    if argv and _is_managed(argv[0]):
        return _in_process(argv, payload, timeout)
    try:
        result = subprocess.run(argv, input=payload, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError) as error:
        return Outcome(2, "", f"BLOCKED: {type(error).__name__}: {error}\n")
    return Outcome(result.returncode, result.stdout, result.stderr)


def emit(outcome: Outcome) -> int:
    """Write the combined answer where the provider reads it and return its exit status."""
    sys.stdout.write(outcome.stdout)
    sys.stderr.write(outcome.stderr)
    return outcome.status


def _is_managed(script: str) -> bool:
    try:
        with Path(script).open(encoding="utf-8", errors="replace") as source:
            return source.readline().rstrip("\n") == MANAGED_SHEBANG
    except OSError:
        return False


def _outcomes(hooks: Iterable[object], payload: str, budget: float) -> Iterator[Outcome]:
    deadline = time.monotonic() + budget
    for hook in hooks:
        if (argv := hook_dispatch.argv(hook)) is None:
            continue
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            yield Outcome(2, "", f"BLOCKED: PreToolUse hooks timed out after {budget:g} seconds\n")
            return
        yield run_hook(argv, payload, min(hook_dispatch.timeout(hook), remaining))


def _in_process(argv: Sequence[str], payload: str, timeout: float) -> Outcome:
    """Run a hook script as `__main__` with its own argv and stdin, then put back what it may have changed.

    A working directory removed under the process is left as it is, since there is nothing to return to.
    """
    out, err = io.StringIO(), io.StringIO()
    cwd = _working_directory()
    saved = (sys.argv, list(sys.path), sys.stdin)
    sys.argv, sys.stdin = list(argv), io.StringIO(payload)
    try:
        with redirect_stdout(out), redirect_stderr(err):
            status = _exit_status(argv[0], timeout)
    finally:
        sys.argv, sys.path[:], sys.stdin = saved
        if cwd is not None:
            os.chdir(cwd)
    return Outcome(status, out.getvalue(), err.getvalue())


def _working_directory() -> str | None:
    try:
        return os.getcwd()  # noqa: PTH109 - Path.cwd() would raise the same way, and only the string is kept
    except OSError:
        return None


def _exit_status(script: str, timeout: float) -> int:
    try:
        with _deadline(timeout):
            runpy.run_path(str(Path(script)), run_name="__main__")
    except SystemExit as exit_:
        return _status(exit_.code)
    except HookTimeoutError:
        print(f"BLOCKED: {Path(script).name} timed out after {timeout:g} seconds", file=sys.stderr)
        return 2
    except Exception as error:
        print(f"BLOCKED: {type(error).__name__}: {error}", file=sys.stderr)
        return 2
    return 0


@contextmanager
def _deadline(seconds: float) -> Generator[None]:
    """Raise HookTimeoutError in the running hook once `seconds` pass; the alarm needs the main thread."""
    if not math.isfinite(seconds) or threading.current_thread() is not threading.main_thread():
        yield
        return

    def expire(_signal: int, _frame: object) -> None:
        raise HookTimeoutError(f"running the hook took longer than {seconds:g} seconds")

    previous = signal.signal(signal.SIGALRM, expire)
    signal.setitimer(signal.ITIMER_REAL, max(seconds, 0.001))
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def _status(code: object) -> int:
    if code is None:
        return 0
    if isinstance(code, int):
        return code
    print(code, file=sys.stderr)
    return 1


def _failure(outcome: Outcome) -> Outcome:
    """Turn a hook that failed without deciding into a refusal the provider reads as one."""
    reason = outcome.stderr if outcome.stderr.strip() else f"BLOCKED: hook exited with status {outcome.status}\n"
    return Outcome(2, outcome.stdout, reason)


def _object(text: str) -> dict | None:
    try:
        value = json.loads(text)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def _line(answer: dict) -> str:
    return json.dumps(answer, ensure_ascii=True, separators=(",", ":")) + "\n"


def _merged(answers: list[dict]) -> dict:
    """Keep the first value of each key, so the deciding answer's fields win over later notices."""
    merged: dict = {}
    for answer in answers:
        merged |= {key: value for key, value in answer.items() if key not in merged}
    return merged
