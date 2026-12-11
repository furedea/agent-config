# Hold production edits until a test run has seen the current tests

## Context and Problem Statement

The tsdd eval (Issue #336, [ADR-0041](0041_evaluate_skills_with_an_own_claude_runner_and_deterministic_graders.md))
found that agents often change production code without the test run TSDD asks for. In the A* train and val runs of
`claude-sonnet-5-5`, 12 of 36 runs wrote a test and then the code without running pytest in between, and 9
refactorings changed code without a passing run first. Runs that loaded the `tsdd` skill passed 7 of 10 times, runs
that did not 3 of 26 times, so skill text alone reaches only the runs that read it. Both failures are visible in the
order of tool calls, so a hook can decide them; see
[ADR-0023](0023_place_skill_responsibilities_at_the_earliest_sufficient_tier.md).

## Considered Options

- Deny a Write or Edit of a Python module in a project with tests unless a pytest run in this session has seen the
    tests as they are now; Red or Green is the agent's to read
- The same rule, but also deny when the run passed after a test change (a new test that does not fail)
- Allow the edit and only add a reminder to the agent's context
- Run the related tests in the hook itself before allowing the edit
- Skill text only

## Decision Outcome

Chosen option: "Deny until a pytest run has seen the current tests", because it is the smallest rule that covers both
failures: a run after the last test change shows Red before an implementation, and a run before a refactoring shows
Green, so the hook need not know which kind of change the agent is making.

- `guard_test_first.py record` runs after every Claude Bash call (PostToolUse and PostToolUseFailure). When the command
    invokes pytest — as its command word, possibly through `python -m`, `uv run`, or an environment assignment — and
    the output carries pytest's summary (`N passed`, `N failed`, `N error`), it stores a digest of the project's test
    files (`test_*.py`, `*_test.py`, `conftest.py`, outside the excluded directories of `related_test_defaults.json`)
    for the session and the project, the nearest directory with `.git`. A simple `cd <path>` chain (also after `;` or
    in a subshell) before the invocation, or a path argument naming the tests, moves the recording to the directory
    the run happened in; a cd target the shell would expand or glob, and a `cd` after the invocation, do not.
- `guard_test_first.py pre` runs in the Claude PreToolUse chain for Write and Edit. It denies an edit of a `.py` file
    that is not a test when the project uses pytest, has a test file, and the stored digest is missing or differs from
    the current one, and names what to run.
- A project uses pytest when it shows pytest's own evidence: a `pytest.ini` or `conftest.py` outside the excluded
    directories, a pytest import in a test file, or the word pytest in a root `pyproject.toml`, `setup.cfg`, `tox.ini`,
    or `requirements*.txt`. A Python project with none of these — unittest, nox, tox, or `make test` projects among
    them — is never held, so no edit waits forever for a pytest run it cannot use. The evidence is read from the files
    as they are now: a project that runs pytest with none of these signs is simply not held, and a root config that
    merely mentions pytest keeps a project held.
- The digest compares contents, so a test changed through Bash counts as a change. The state lives in
    `${XDG_STATE_HOME:-~/.local/state}/agent-harness/test-first/<session>.json`, is written only by the hooks, and
    expires after seven days.
- The first version covers Claude and pytest projects only.

Measured on val (8 tasks × 3 runs, `claude-sonnet-5-5`, effort medium, the skill as of this change), interleaved and
run at the same time: with the guard 13/24 passed (6, 3, 4 per repetition), without it 8/24 (3, 3, 2). Median turns
rose from 7.0 to 7.5 (mean 6.2 to 7.6), median input tokens from 57,918 to 72,799, and the cost of the batch from
$1.43 to $1.65. The guard denied one edit in 10 of 24 runs. Simulated on the Claude sessions of the month before
2026-12-10, it would deny an edit in 24 of 51 sessions that edited Python production code, 29 of 709 such edits,
at most twice per session.

### Consequences

- Good, because the order TSDD asks for is enforced in every session, whether or not the skill was loaded, and the
    denial says what to run.
- Good, because a session that already runs its tests before editing never sees a denial.
- Bad, because the first production edit of a session costs a test run and a turn even for a change no test covers;
    in a large repository the agent has to choose the related tests to keep that run short.
- Bad, because production code edited through Bash (`sed -i`, a redirection) is not held, and in a pytest project a
    test runner other than pytest (`just test`, `make test`) does not count as a run.
- Bad, because the recorder reads only the Bash call's command line, output, and working directory: a command that
    invokes pytest and prints a summary counts as a run there, a complex shell construction (a variable or glob cd
    target, a subshell the run leaves) records nothing or misses, and tests changed later in the same call count as
    seen. The guard nudges the order; it does not prove it.
- Bad, because a run that passed after a test change is accepted, so a new test that does not fail still reaches the
    implementation; whether it should fail is the agent's judgment.

## More Information

Dropped for these reasons:

- Denying a passing run after a test change: adding characterization tests before a refactoring is the same sequence
    and must pass.
- A reminder only: the eval runs show that instructions the agent may skip are the problem being solved.
- Running the tests in the hook: the agent would not see the failure it is meant to read, and a slow suite would
    stall every edit.
- Skill text only: it reaches only the runs that load the skill.
