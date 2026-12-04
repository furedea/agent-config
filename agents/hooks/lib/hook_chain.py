"""Run one tool call's PreToolUse hooks in this process and answer as the strictest of them.

The providers used to start every hook as its own process and combine the answers themselves. Running the
hooks here keeps each hook's own output contract, shares the process-local shfmt and grep results between
them, and stops at the first denial, since nothing a later hook says can lift it.
"""

import io
import json
import os
import runpy
import subprocess
import sys
from collections.abc import Iterable, Iterator, Sequence
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import hook_dispatch

Decision = Literal["allow", "ask", "deny"]
DENIALS = frozenset({"block", "deny"})
REVIEWS = frozenset({"ask", "force_ask"})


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
        values = {answer.get("decision"), specific.get("permissionDecision") if isinstance(specific, dict) else None}
        if values & DENIALS:
            return "deny"
        return "ask" if values & REVIEWS else "allow"

    @property
    def answer(self) -> dict:
        """The JSON object the hook printed, or an empty one when it printed none."""
        try:
            value = json.loads(self.stdout) if self.stdout.strip() else {}
        except ValueError:
            return {}
        return value if isinstance(value, dict) else {}


def run(groups: list, tool_name: str, payload: str) -> Outcome:
    """Run the hooks of every group matching `tool_name`, in order, and answer for all of them."""
    return combine(_outcomes(hook_dispatch.matching_hooks(groups, tool_name), payload))


def combine(outcomes: Iterable[Outcome]) -> Outcome:
    """Answer with the first denial, else the first review beside the others' notices, else the merged notices.

    `outcomes` is consumed lazily, so the hooks after a denial never run.
    """
    review: Outcome | None = None
    answers: list[dict] = []
    for outcome in outcomes:
        decision = outcome.decision
        if decision == "deny":
            return outcome if outcome.status in {0, 2} else _failure(outcome)
        if decision == "ask" and review is None:
            review = outcome
        else:
            answers.append(outcome.answer)
    if review is not None:
        answers.insert(0, review.answer)
    merged = _merged(answers)
    stdout = json.dumps(merged, ensure_ascii=True, separators=(",", ":")) + "\n" if merged else ""
    return Outcome(0, stdout, review.stderr if review else "")


def run_hook(argv: Sequence[str], payload: str, timeout: float) -> Outcome:
    """Run one hook command on `payload`; a Python script runs in this process, anything else as a process."""
    if argv and argv[0].endswith(".py"):
        return _in_process(argv, payload)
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


def _outcomes(hooks: Iterable[object], payload: str) -> Iterator[Outcome]:
    for hook in hooks:
        if (argv := hook_dispatch.argv(hook)) is not None:
            yield run_hook(argv, payload, hook_dispatch.timeout(hook))


def _in_process(argv: Sequence[str], payload: str) -> Outcome:
    """Run a hook script as `__main__` with its own argv and stdin, then put back what it may have changed."""
    out, err = io.StringIO(), io.StringIO()
    saved = (Path.cwd(), sys.argv, list(sys.path), sys.stdin)
    sys.argv, sys.stdin = list(argv), io.StringIO(payload)
    try:
        with redirect_stdout(out), redirect_stderr(err):
            status = _exit_status(argv[0])
    finally:
        os.chdir(saved[0])
        sys.argv, sys.path[:], sys.stdin = saved[1], saved[2], saved[3]
    return Outcome(status, out.getvalue(), err.getvalue())


def _exit_status(script: str) -> int:
    try:
        runpy.run_path(str(Path(script)), run_name="__main__")
    except SystemExit as exit_:
        return _status(exit_.code)
    except Exception as error:
        print(f"BLOCKED: {type(error).__name__}: {error}", file=sys.stderr)
        return 2
    return 0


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


def _merged(answers: list[dict]) -> dict:
    """Keep the first value of each key, so the deciding answer's fields win over later notices."""
    merged: dict = {}
    for answer in answers:
        merged |= {key: value for key, value in answer.items() if key not in merged}
    return merged
