# Hold unmarked tests to a pure contract at run time

## Context and Problem Statement

A change to `pyproject.toml`, `uv.lock`, or a `conftest.py`, or to a source that no test name matches, made Stop run
the whole pytest suite of this repository: about 6,600 tests that took 334 s locally on 2026-12-09 and hit the 300 s
cut-off of a check, against the 60 s budget of the Stop layer. Most of that time is process start-up: in the first
run of the suite under the check below, 77% of the tests started a process (grep for the command policy's POSIX
regular expressions, git, shfmt, a provider CLI). Nothing told a test author that a test was slow or why, and no
rule said which tests Stop may skip. Issue #337 asks for a fast set of tests that a mechanism, not skill text,
keeps fast.

## Considered Options

- Treat a test without the `stateful` marker as pure; a pytest plugin fails a pure test that starts a process, uses
    the network, writes outside a temporary directory, or spends more than its CPU-time budget; Stop runs every pure
    test and only the stateful tests of the files a change selects
- The same contract enforced by pytest-socket and pytest-timeout
- Reject stateful fixtures (`tmp_path`, `monkeypatch`) in unmarked tests at collection, as the main check
- Describe the pure contract in the `tsdd` skill only
- Keep running the full suite at Stop and make each test faster

## Decision Outcome

Chosen option: "Treat a test without the `stateful` marker as pure, enforced at run time, and run the pure tests at
Stop", because a run-time check sees the effect itself, wherever it happens in the code under test, and fails the test
with the way out (mark it, or extract the logic), while skill text and fixture names only describe intent. With the
contract enforced, Stop can run the pure tests on every broad change without reading the tests.

- The check is an audit hook (`sys.addaudithook`), installed by
    [`tests/pure_test_guard.py`](../../tests/pure_test_guard.py), active only while an unmarked test runs. It stops
    the effect before it happens, so a test cannot start a process even when the code under test catches the
    exception. Writing inside the temporary directory is pure: it is fast and the test owns it.
- The budget is 0.5 s of CPU time for the test body: on 2026-12-09 the 99th percentile of the pure tests was
    0.04 s and the slowest outside the z3 solver tests 0.13 s. CPU time, not wall time, so another agent loading the machine does not fail a test; mutmut, whose
    instrumentation slows every call, runs without the budget.
- A fixture that starts a process (`run_cli`, `git_project`, `checkout_of`, `agent_harness`) fails an unmarked test
    that requests it before any fixture runs. The markers `integration`, `host`, and `needs_jev_lint` already declare
    a process or the machine's state, so they imply `stateful`.
- The Stop selection is part of the shared hooks, so it applies to every Python project: a project without the
    marker has only pure tests and keeps running its full suite, and a `-m` in the project's `addopts` or `PYTEST_ADDOPTS` is kept by
    joining it with `and`. CI runs every test.

### Consequences

- Good, because a broad change reaches Stop with the pure suite, which stays fast because a slow or stateful test
    cannot join it without failing.
- Good, because the failure message tells the author what to do at the moment the test is written.
- Bad, because a stateful test that a change breaks without selecting its file is found by CI, not at Stop.
- Bad, because audit events see only Python-level effects: a C extension that opens a socket or writes a file
    without raising an audit event is not stopped.
- Bad, because most tests of the command guards stay stateful: the command policy matches POSIX regular expressions
    with the system grep and parses shell with shfmt, so pure tests of those decisions need a pure engine first.

## More Information

Dropped for these reasons:

- pytest-socket and pytest-timeout: the audit hook is needed for processes and file writes anyway and covers sockets
    the same way; pytest-timeout interrupts on wall time, which a loaded machine inflates, and neither message names
    the marker.
- Rejecting `tmp_path` or `monkeypatch` at collection: both are used by fast tests (a file in the temporary
    directory, a faked attribute), and a fixture name cannot tell a `monkeypatch.setattr` from a process. Only
    fixtures that start a process are rejected, as a secondary check.
- The skill text alone: it would be read only when the author already knows the rule; see
    [Place skill responsibilities at the earliest sufficient tier](0023_place_skill_responsibilities_at_the_earliest_sufficient_tier.md).
- Faster tests alone: without a contract, a new slow test joins the full suite unnoticed.

The layer budgets are in
[Budget each feedback layer and report runs over budget](0040_budget_each_feedback_layer_and_report_runs_over_budget.md).
