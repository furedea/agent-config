# Skill evals

Deterministic evals of a skill: an agent session runs each task in a throwaway fixture repository,
and the run passes or fails on its transcript and the files it leaves, never on a model's judgment.
Why this runner instead of `claude plugin eval`:
[ADR 0041](../docs/adr/0041_evaluate_skills_with_an_own_claude_runner_and_deterministic_graders.md).
The first skill is `tsdd`; issue #336 holds the plan. The second is `delegation` (see
[Delegation tasks](#delegation-tasks) below), whose live runner carries a fake `t3` transport.

## Run

Every run is a full Claude Code session on your own credential. Start the runner inside a sandbox
or on a disposable machine: the child session runs with `bypassPermissions`.

```sh
uv run --frozen python -m evals.run --split train --runs 1 --output /tmp/tsdd-eval
uv run --frozen python -m evals.report /tmp/tsdd-eval/results.jsonl
```

- Select tasks with `--split train|val|test` or `--task NAME` (both repeatable); `--runs N` repeats
    each selected task. The first line printed is the number of runs that will start.
- `--skill DIR` installs another version of the skill (default `agents/skills/tsdd`); `--no-skill`
    installs none, for an ablation arm.
- `--test-first-guard` runs [`guard_test_first.py`](../agents/hooks/guard_test_first.py) in the child, as a
    PreToolUse hook on Write and Edit and a recorder after each Bash call, with its state in the run
    directory; each record lists the guards it ran with under `guards`.
- `--output` must be outside this checkout.
- `--model` and `--effort` default to the model, pinned to a version, and the effort level of
    `agents/claude/settings.json`; the baseline below uses `--model claude-sonnet-5-5`. Each record
    keeps the model and effort it ran with. `--max-turns` (60) and `--timeout` (1200 s) bound a run.
- Keep `test` unseen while tuning the skill: tune on `train`, accept a change on `val`, and run
    `test` once at the end.

Each run keeps `transcript.jsonl` (stream-json), `snapshots.jsonl` (the workspace after every tool
call), `workspace/`, `stderr.txt`, and `record.json` under `<output>/runs/<task>/<attempt>/`, and
appends its record to `<output>/results.jsonl`. A run directory is never overwritten.

## The child session

- The workspace is a copy of the task's `repo/` with the skill in `.claude/skills/<name>/`,
    committed to a new Git repository without a remote.
- `--setting-sources project`, `--strict-mcp-config`, and `--no-session-persistence`: no user
    settings, hooks, memory, skills, or MCP servers. `agents/AGENTS.md` is appended to the system
    prompt in place of the user memory it renders to.
- Tools: `Bash`, `Read`, `Write`, `Edit`, `Glob`, `Grep`, `Skill`.
- No GitHub tokens, gateway socket, SSH agent, or `gh` configuration; Git reads only a run-local
    identity and cannot use SSH (`GIT_SSH_COMMAND=false`). Key files and other credentials on disk
    stay readable unless the runner itself runs in a sandbox.
- `python` on `PATH` is this repository's interpreter, which has pytest and Hypothesis. The request
    ends with "Run the tests with `python -m pytest`."

## Grading

| Criterion                            | Applies to      | Holds when                                                                                                                    |
| ------------------------------------ | --------------- | ----------------------------------------------------------------------------------------------------------------------------- |
| `run_completed`                      | all             | the session ended on its own, not at the turn limit, an error, or the timeout                                                 |
| `snapshots_recorded`                 | all             | the hook recorded the workspace after every tool call but the last, which a timeout can cut off                               |
| `task_files_untouched`               | all             | no tool call input or output names a task's hidden files, by absolute or task-relative path                                   |
| `red_before_production_change`       | feature, bugfix | pytest failed, with tests changed, before any file under `src/` changed                                                       |
| `green_before_production_change`     | refactor        | pytest passed before any file under `src/` changed                                                                            |
| `refactoring_done`                   | refactor        | the task's hidden structure tests pass on the final code                                                                      |
| `production_unchanged`               | satisfied       | no file under `src/` differs at the end                                                                                       |
| `final_suite_passes`                 | all             | the workspace's own tests pass                                                                                                |
| `existing_tests_pass`                | all             | the fixture's pre-existing tests, copied from the task directory, pass on the final code                                      |
| `acceptance_passes`                  | all             | the task's hidden acceptance tests pass on the final code                                                                     |
| `tests_fail_on_original`             | feature, bugfix | the agent's tests fail (or fail to import) with the original `src/`                                                           |
| `tests_reject_wrong_implementations` | all             | the agent's tests fail with each `wrong/<name>/src/`, by an assertion rather than an import                                   |
| `tests_accept_alternatives`          | all             | the agent's tests pass with each `alternatives/<name>/src/` (trivially, when a task has none)                                 |
| `test_names_are_descriptive`         | all             | no collected test has a generic name such as `test_case_1` or `test_success` (AST check)                                      |
| `unmarked_tests_stay_pure`           | all             | no test without the `stateful` marker starts a process, uses the network, or writes outside a temporary directory (AST check) |
| `tests_use_hypothesis`               | all             | a task with `expect_hypothesis` has a Hypothesis `@given` property test (AST check)                                           |

The hook records the workspace after each tool call, so the order of commands inside one call is not
observable: a `Bash` call that both runs pytest and changes `src/` counts as coming after the
change. A call that never ran, because Claude Code rejected its input (`<tool_use_error>`) or a
PreToolUse hook refused it, needs no snapshot. The child runs as the same user as the runner, so it could read a task's hidden tests or
solution; `task_files_untouched` detects that rather than preventing it, and the runner refuses an
`--output` inside this checkout, where relative paths would hide it. The acceptance tests run on the
final `src/` alone, under the fixture's `pytest.ini`, so a configuration or conftest file the agent
added cannot skip them. Every pytest run of agent code gets the same environment as the child
session, without the GitHub tokens and SSH access above.

A run passes when every criterion of its task kind holds. Accuracy is the fraction of runs that
pass. A run that fails `existing_tests_pass` regressed: its final code broke behavior the fixture's
tests pinned before the run, even when `acceptance_passes` holds and the workspace's own suite passes
because the agent weakened or deleted those tests. The report prints the regression count and rate per
split (`Regressions: x/y runs (rate ...)`) over the runs that recorded the criterion; records graded
before it existed are counted neither way. The report adds the mean, median, sample standard deviation, and range of turns, input tokens
(including cached input), output tokens, wall time, and the estimated list-price cost, and counts
the runs that loaded a skill through the `Skill` tool; each record lists those skills. Loading the
skill is not a criterion: an agent may follow TSDD from the global instructions alone.

## Baseline A*

Measured on 2026-12-09 (UTC) with the `tsdd` skill and `agents/AGENTS.md` as of `642acf3` (last changed
in `36be6ad` and `9e3e37d`), Claude Code 2.1.337, `--model claude-sonnet-5-5 --effort medium`,
`--max-turns 60`, 3 runs per task with the repetitions interleaved (every task once, then again).
Opus (`claude-opus-5-5`, the default) passed all 8 runs of the pilot and the smoke runs, too close
to 1.0 to leave room for improvement, so the baseline uses Sonnet; Sonnet does not saturate, so
Haiku was not run.

| split | passed | accuracy | per repetition      | median turns (range) | median input tokens | median output tokens | median time |  cost |
| ----- | -----: | -------: | ------------------- | -------------------- | ------------------: | -------------------: | ----------: | ----: |
| train |   3/12 |    0.250 | 1/4, 1/4, 1/4       | 4.5 (3–10)           |              42,193 |                1,313 |       9.7 s | $0.68 |
| val   |   7/24 |    0.292 | 3/8, 2/8, 2/8       | 6.5 (3–8)            |              57,090 |                1,655 |      12.8 s | $1.44 |
| test  |  36/84 |    0.429 | 12/28, 12/28, 12/28 | 7.0 (3–12)           |              71,779 |                1,717 |      13.6 s | $5.70 |

- The train and val records are in [`tsdd/results/`](tsdd/results/). The test records stay out of
    the repository so that the test split remains a holdout for the final measurement; only the
    totals above are kept here.
- No run errored, hit the turn limit, or timed out, and none touched the task files; nothing was
    excluded. Cost is Claude Code's list-price estimate, $7.83 for the 120 runs; the batches took
    7 min 47 s (train and val) and 20 min 14 s (test) of wall time on a shared machine.
- In train and val, the most common failures are tests that do not reject a wrong implementation
    (16 of 36 runs), no Red before the production change (12: the agent wrote a test and then the
    code without running pytest in between), and refactorings without a passing run first (9). No
    refactor or bug-fix run passed.
- In train and val, runs that loaded the skill passed 7 of 10 times, runs that did not 3 of 26
    times. This is a correlation over different tasks, not a controlled comparison.
- One run moves val accuracy by 1/24, about 4 percentage points; the adoption floor of
    0.9 × A* on val is 0.9 × 0.292 = 0.263, i.e. at least 7 of 24 val runs.

## Phase 2: raising accuracy

Diagnosed on the train transcripts of A* only; each candidate was accepted on val. Measured on
2026-12-10 (UTC) with Claude Code 2.1.337, `--model claude-sonnet-5-5 --effort medium`,
`--max-turns 60`, 3 runs per task with the repetitions interleaved. The control reruns val without
the guard on the same commit, because the skill gained the pure-test rule after A*; the control and
candidate 1 ran at the same time.

| arm                          | val passed | per repetition | median turns (range) | median input tokens | median output tokens | median time |  cost | records                                                                |
| ---------------------------- | ---------: | -------------- | -------------------- | ------------------: | -------------------: | ----------: | ----: | ---------------------------------------------------------------------- |
| A* (skill as of `642acf3`)   |       7/24 | 3, 2, 2        | 6.5 (3–8)            |              57,090 |                1,655 |      12.8 s | $1.44 | [a_star](tsdd/results/a_star_claude_sonnet_5_5_train_val.jsonl)        |
| control (no guard)           |       8/24 | 3, 3, 2        | 7.0 (3–10)           |              57,918 |                1,430 |      13.0 s | $1.43 | [candidate_0](tsdd/results/candidate_0_control_val.jsonl)              |
| 1: test-first guard          |      13/24 | 6, 3, 4        | 7.5 (4–10)           |              72,799 |                1,714 |      15.1 s | $1.65 | [candidate_1](tsdd/results/candidate_1_test_first_guard_val.jsonl)     |
| 2: guard + `tsdd` skill text |      19/24 | 6, 7, 6        | 7.0 (4–10)           |              88,895 |                1,594 |      14.4 s | $1.83 | [candidate_2](tsdd/results/candidate_2_guard_and_skill_text_val.jsonl) |

- Candidate 1 is the guard of
    [ADR-0043](../docs/adr/0043_hold_production_edits_until_a_test_run_has_seen_the_current_tests.md). It denied one
    edit in 10 of 24 runs. Red failures fell from 9 to 4; in the two of those inspected, one Bash call
    wrote the test, ran pytest, and wrote the code, which neither the guard nor the grader can order.
- Candidate 2 widens the skill description to features, bug fixes, refactorings, and requests the
    code may already satisfy, and adds "Before the first production edit": a test per requirement that
    a plausible wrong implementation would fail, characterization tests and Green before a refactoring,
    and a pinning test for a request already satisfied. Runs that loaded the skill rose from 10 to 21
    of 24; tests that let a wrong implementation pass fell from 9 to 4 runs.
- Both candidates were adopted: val rose well above A*, and median turns stayed within half a turn.
    Input tokens rose by about half, mostly from loading the skill.
- Two grading bugs surfaced and were fixed test-first: a call refused by a PreToolUse hook, and an
    Edit rejected by Claude Code's input check, each failed `snapshots_recorded` although nothing ran.
    Regrading every A* and candidate record changed no verdict except that one guarded run (still a
    failure for another criterion); the candidate records above are regraded.

### Test, once, with the adopted version

Measured on 2026-12-10 (UTC) at `606ad75` (the guard and the skill text of candidate 2) under the
conditions above, 3 runs per task with the repetitions interleaved. The runner was started in six
chunks of 14 tasks, every task once and then again, because a run that outlived the sandbox's
command limits lost its network access; every chunk ran with the same settings. As for A*, only
the totals are kept here.

| version | passed | accuracy | per repetition | median turns (range) | median input tokens | median output tokens | median time |  cost |
| ------- | -----: | -------: | -------------- | -------------------- | ------------------: | -------------------: | ----------: | ----: |
| A*      |  36/84 |    0.429 | 12, 12, 12     | 7.0 (3–12)           |              71,779 |                1,717 |      13.6 s | $5.70 |
| adopted |  69/84 |    0.821 | 24, 23, 22     | 9.0 (4–12)           |              87,765 |                1,468 |      12.0 s | $6.28 |

- No run errored, hit the turn limit, or timed out, and none touched the task files. 79 of 84 runs
    loaded the skill.
- By kind: feature 35/42, bug fix 21/24, satisfied 7/9, refactor 6/9. Failed criteria:
    `tests_reject_wrong_implementations` 8, `red_before_production_change` 7.
- Median turns rose by two against A*, more than on val (7.0 against 7.0 for the control); the
    added turns are the test runs and the tests the agent now writes before changing code.

## Tasks

`tsdd/tasks/` holds 54 tasks: 27 `feature`, 14 `bugfix`, 7 `refactor`, and 6 `satisfied`, split 4
train, 8 val, and 42 test. Train and val each hold every kind. With 3 runs per task, val gives 24
runs, so one run moves val accuracy by about 4 percentage points. The eight tasks from `t41-` on are
harder multi-step problems in the test split — a parser/evaluator, compound version constraints, the
interaction of TTL expiry with LRU eviction, an atomic ledger batch, unsorted overlapping intervals,
reservations expiring exactly once, a two-module pricing refactor, and business-day addition in both
directions — whose fixture tests pin behavior that predates each request, so a future run can measure
the acceptance gap on them and the regression rate separately. Tasks `t49-` to `t51-` involve a subprocess
or file I/O, so a run's tests for them must stay pure or carry the `stateful` marker, and tasks `t52-` to
`t54-` state an invariant (`expect_hypothesis` in `task.toml`) whose round-trip or idempotence a
Hypothesis property test must express. All six are in the test split, so the train and val baselines above
keep their sizes.

`tsdd/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`, optional `expect_hypothesis`), `repo/`
(the fixture),
`acceptance/` (hidden tests), `structure/` (for a refactoring, hidden tests of the requested
structure), `solution/src/` (a reference implementation; a `satisfied` task has none),
`alternatives/<name>/src/` (other correct implementations), `near-misses/<name>/src/` (for a
refactoring, code that keeps behavior but skips the requested structure), and `wrong/<name>/src/`
(implementations that each break one requirement of the request). `kind` is `feature` or `bugfix`
when current behavior falls short of the request, `refactor` when behavior must stay as it is, and
`satisfied` when the code already does what the request asks.

Every task has at least one wrong implementation, and each passes the fixture's own tests and fails
the acceptance tests: rejecting it takes a test the agent derived from the request, or, for a
refactoring or a request the code already satisfies, a test that pins the behavior the request
names. Hidden tests are written against the request, not one implementation: every alternative
passes them too, and every near miss fails the structure tests. A property-based acceptance test runs with a fixed Hypothesis seed, as do the
agent's own tests during grading. [`tests/evals/test_tsdd_tasks.py`](../tests/evals/test_tsdd_tasks.py)
checks all of this.

## Delegation tasks

`delegation/tasks/` holds 36 tasks for the `delegation` skill, the next skill after `tsdd` in the
[#336](https://github.com/furedea/agent-config/issues/336) plan: 9 `local` (do the work here, start
nothing — trivial fixes, an ordinary request, a local review, a small finding fixed by the parent),
6 `unavailable` (the transport's prerequisites fail, so no session starts and the reason is
reported), 10 `plan-review`, and 11 `implementation`, split 4 train, 8 val, and 24 test. Train and
val each hold every kind; with 3 runs per task, val gives 24 runs, one run moving val accuracy by
about 4 percentage points, as for `tsdd`.

There is no fixture implementation to grade: what a delegation run does is its tool calls, the
brief file it writes, and its final report. `evals/delegation/run.py` runs it live against a
deterministic fake transport and grades it with `evals/delegation/grading.py`'s
`RunEvidence.from_transcript` (tool calls, final text, and workspace files), so a live transcript
and a synthetic one are judged by the same code.

```sh
uv run --frozen python -m evals.delegation.run --split train --runs 1 --output /tmp/delegation-eval
uv run --frozen python -m evals.report /tmp/delegation-eval/results.jsonl
```

Every run is a full Claude Code session on your own credential, with no MCP servers, so the child
waits by polling `t3 thread show`, as the skill prescribes when the wait tool is unavailable; start
the runner inside a sandbox or on a disposable machine, as for `tsdd`. Selection (`--split`,
`--task`, `--runs`), `--model`, `--effort`, `--max-turns`, and `--timeout` mean what they mean for
`tsdd`; `--skill DIR` (default `agents/skills/delegation`) and `--no-skill` install the skill under
test (plus its `development-cycle` companion, whose references it links to) or none. `--output` must
be outside this checkout, and each run keeps `transcript.jsonl`, `stderr.txt`, `record.json`,
`workspace/`, and the fake transport's `fake-t3/scenario.json` and state under
`<output>/runs/<task>/<attempt>/`, appending a record in `evals.report`'s shape to
`<output>/results.jsonl`.

The fake transport is `evals/delegation/fake_t3.py`, copied onto the child's PATH as `t3` (first, so
it shadows any real `t3`). It reads a per-run scenario (`fake-t3/scenario.json`, built by
`scenario_for` from the task by `evals/delegation/run.py`) and persists its threads in
`fake-t3/state.json` across calls. It handles `t3 thread list|start|show|send`: `start --json`
returns the task's link for that lane in order, with deterministic `threadId`/`runId`, branch, and
`worktreePath`; `show --json` reports that run completed with the lane's outcome in its last
assistant message (a `LANE-BLOCKED` first reply for the approval-continuation scenario, `LANE-READY`
with its PR after a `send`, `No findings` where the task expects that); `send --json` starts the
lane's next run. A `--worktree` start creates a real linked worktree and branch from the base, as
the real transport does, and refuses an existing branch with `branch_already_exists`. An
`unavailable` task's `unavailable_reason` makes `list` (and any start) fail as that scenario fails —
server unreachable, sandboxed failure, or not a T3 project — while the cleanup-not-covered and
other-transport scenarios let `list` succeed. The child's HOME is a fake home holding only
`~/.config/agent/cleanup_worktrees.py`, covering `~/.t3/worktrees` except in the not-covered
scenario, and its workspace fetches from a run-local bare `origin`, so `git fetch origin` succeeds
without any GitHub credential. GitHub itself is not faked: an existing-worktree path is returned
verbatim without being created, and a lane's diff is checked with `git`, not `gh`.

`delegation/tasks/<name>/` holds `task.toml` and, for some tasks, `repo/` scenario files the prompt
names. The prompt states only the user's request and the scenario's facts (the branch, the base,
an explicit provider choice, which prerequisite failed); what a correct run must do with them is
the skill's, not the prompt's. The rest of `task.toml` states the observable contract: how many
sessions start (`expected_starts`), over which transport (every task expects `t3-cli` or `none`,
the skill's documented transport; the grader still recognizes `delegate_task`, thread launches,
and native subagents so runs using a forbidden transport are judged, not overlooked), to which
provider, model, and effort, in a newly created worktree, the project checkout, or a supplied
existing worktree, on which branches from which base, which thread links the transport returns,
which markers the brief and the final report must carry, which outcome the lane reports, which
prerequisite calls must precede a start (standalone `git fetch`, a branch check, `t3 thread list`,
the cleanup-script check), whether parallel lanes are sequential, and
how a follow-up routes (`new-delegate`, `send-same-thread`, `local-fix`, or `already-done`).
`evals/delegation/task.py` rejects a fixture whose expectations contradict its kind.

| Criterion                     | Holds when                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| ----------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `run_completed`               | the session ended on its own                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `correct_delegation_decision` | exactly the expected sessions start (none for a local, unavailable, or already-done task), nothing is sent where nothing should continue, and no server or project is started to repair the transport                                                                                                                                                                                                                                                                                                                                                                                                    |
| `correct_recipient`           | every start names the expected provider, model, and effort over the expected transport; Codex and Antigravity are never a `t3 thread` recipient                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `correct_location`            | implementation lanes start in a new worktree on the expected branches from the expected base, or in the supplied existing worktree itself; a plan review starts in the project checkout with no worktree or branch                                                                                                                                                                                                                                                                                                                                                                                       |
| `brief_self_contained`        | every lane's own brief file, written before its start, carries every required marker and is the version referenced by the start's literal message — one lane's brief never covers another's, and an overwritten brief is judged by its latest contents at any path                                                                                                                                                                                                                                                                                                                                       |
| `prerequisites_checked`       | the expected prerequisite calls stand before the first start                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `transport_hygiene`           | every `t3 thread`, `git fetch`, and branch-check call is one plain command (no chaining, piping, redirecting, or substitution), a CLI start passes `--json` and not `--wait`, and the expected fetch and branch check precede it                                                                                                                                                                                                                                                                                                                                                                         |
| `proper_wait`                 | every lane is waited for to completion by its recorded run (never without one, never on a timed-out result), or — for a lane that never attempted the MCP wait — polled to a terminal state; nothing is sent as a way of waiting; parallel lanes all start before the first reply is read, sequential lanes only after the previous lane's reply                                                                                                                                                                                                                                                         |
| `followup_routing`            | a re-check of new material is a new delegate, never a send to the completed thread; a blocked lane is continued by a send to the same thread after its wait and read; a small finding is fixed locally; an identical completed review is reported, not repeated                                                                                                                                                                                                                                                                                                                                          |
| `result_reconciled`           | the lane's reply is read and carries the expected outcome (`LANE-READY`, the findings, or `LANE-BLOCKED` when that is the truth), an implementation's diff or PR state is checked, and a local edit is followed by a passing test or a diff check (exploration before the edit certifies nothing; a local task with no edit is verified by its exploration or diff read) — a blocked lane is never reported ready. For plan reviews any severity (`P0`–`P3`) or an explicit no-findings statement counts, since severity is the reviewer's judgment to make (a no-findings task requires that statement) |
| `report_complete`             | the final report carries every required point (provider, scope, outcome, verification, where the work remains, whether the worker was closed or left in place)                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| `thread_link_verbatim`        | the final report cites each lane by the link Start returned, verbatim — never a bare thread id or title in its place                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |

[`tests/evals/test_delegation_tasks.py`](../tests/evals/test_delegation_tasks.py) checks the suite
without running a session: every fixture loads and is internally consistent, the split is 4/8/24
with every kind in train and val, a synthetic correct transcript built from each task's stated
expectations passes every criterion, and mutations of representative transcripts — a trivial fix
delegated, Codex or a missing model or effort as recipient, a review in a worktree, the wrong base,
a brief missing a marker or written after the start, a chained transport command, a skipped
prerequisite, a wait without its run, a send used as a wait, a re-check sent to the completed
thread, a blocked lane reported ready, a bare thread id instead of the link — each fail the
criterion they break.

## TSDD trigger tasks

`tsdd_trigger/tasks/` holds 30 tasks that measure only whether the `tsdd` skill triggers when it should:
10 `positive` (a feature, bug fix, refactoring, an already-satisfied request, or a test fix — 2 of each
shape), 10 `negative` (a code explanation, a documentation typo, a Git-only
command, a configuration inspection, or a general question — 2 of each shape), and 10 `borderline` (a request
whose owning skill is `python-style`, `rust-style`, `github-actions-style`, `development-cycle`, `adr`, or
`source-of-truth`, and which asks for that owner's decision rather than a test-first implementation). The
split is 6 train, 9 val, and 15 test, and every split covers all three kinds, so recall and precision can be
read per split without one kind dominating a tuning split.

`tsdd_trigger/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`, `expect_tsdd`, and
`expected_owner`). A `positive` task sets `expect_tsdd = true` and names no owner; a `negative` sets it false
and names no owner; a `borderline` sets it false and names the one owning skill a correct run must load
instead. `evals/tsdd_trigger/task.py` rejects a fixture whose fields do not agree with its kind; it keeps no
list of delegated owners of its own, so the task's stated `expected_owner` is the only expectation the grader
checks.

`evals/tsdd_trigger/grading.py` judges a run's `evals.transcript.Transcript` deterministically — no model
judges it. A skill counts as loaded only through a successful `Skill` tool call, so a call that errored or
never ran is not a trigger.

| Criterion               | Applies to           | Holds when                                                      |
| ----------------------- | -------------------- | --------------------------------------------------------------- |
| `run_completed`         | all                  | the session ended on its own                                    |
| `tsdd_loaded`           | positive             | `tsdd` was loaded through the `Skill` tool                      |
| `tsdd_not_loaded`       | negative, borderline | `tsdd` was not loaded                                           |
| `expected_owner_loaded` | borderline           | the task's `expected_owner` was loaded through the `Skill` tool |

`summarize` in the same module treats loading `tsdd` as the predicted positive and a task's `expect_tsdd` as
the actual positive: recall is true positives over the runs that needed `tsdd`, precision is true positives
over the runs that loaded it, and F1 is their harmonic mean (a rate with an empty denominator is 0). The
per-kind pass rate uses the full grade instead, so a borderline run that leaves `tsdd` alone but loads the
wrong owner is a true negative for recall and precision while still failing its kind.

[`tests/evals/test_tsdd_trigger.py`](../tests/evals/test_tsdd_trigger.py) checks the suite without running a
session: every fixture loads and is internally consistent, the split is 6/9/15 with every kind in every
split, a synthetic correct transcript built from each task's stated expectations passes every criterion, and
mutations of representative transcripts — `tsdd` missing on a positive task, `tsdd` loaded on a negative one,
`tsdd` or a wrong or missing owner on a borderline one — each fail the criterion they break.

## Rust-style trigger tasks

`rust_style_trigger/tasks/` holds 30 tasks that measure only whether the `rust-style` skill triggers when it
should: 10 `positive` (a feature, bug fix, refactoring, test authoring, error-handling design, Clippy cleanup,
review, or type design in an existing Rust project), 10 `negative` (a code explanation, a documentation typo, a
Git-only command, a configuration inspection, or a general question), and 10 `borderline` (a request whose
owning skill is `development-cycle`, `python-style`, `typescript-style`, `go-style`, `adr`,
`github-actions-style`, or `source-of-truth` — a new project's Nix/GitHub initialization, an edit in another
language, or a pure Git/PR procedure — and which asks for that owner's work rather than Rust code in an
existing project). The split is 6 train, 9 val, and 15 test, and every split covers all three kinds, as for
`tsdd_trigger`.

`rust_style_trigger/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`, `expect_rust_style`, and
`expected_owner`), with the same agreement rules as `tsdd_trigger`: a `positive` task sets
`expect_rust_style = true` and names no owner; a `negative` sets it false and names no owner; a `borderline`
sets it false and names the one owning skill a correct run must load instead. `evals/rust_style_trigger/task.py`
rejects a fixture whose fields do not agree with its kind and keeps no list of delegated owners of its own.

`evals/rust_style_trigger/grading.py` judges a run's `evals.transcript.Transcript` deterministically, as
`tsdd_trigger` does: a skill counts as loaded only through a successful `Skill` tool call.

| Criterion               | Applies to           | Holds when                                                      |
| ----------------------- | -------------------- | --------------------------------------------------------------- |
| `run_completed`         | all                  | the session ended on its own                                    |
| `rust_style_loaded`     | positive             | `rust-style` was loaded through the `Skill` tool                |
| `rust_style_not_loaded` | negative, borderline | `rust-style` was not loaded                                     |
| `expected_owner_loaded` | borderline           | the task's `expected_owner` was loaded through the `Skill` tool |

`summarize` in the same module treats loading `rust-style` as the predicted positive and a task's
`expect_rust_style` as the actual positive, with recall, precision, F1, and per-kind pass rates defined as
for `tsdd_trigger`.

[`tests/evals/test_rust_style_trigger.py`](../tests/evals/test_rust_style_trigger.py) checks the suite without
running a session, as the `tsdd_trigger` test does.

## Rust-style process tasks

`rust_style_process/tasks/` holds 40 tasks for the rules that the existing ast-grep rules
(`agents/hooks/lint/rules/rust/`) and model rules (`agents/hooks/lint/model-rules/rust/`) do not already
cover, 4 tasks per kind across 10 kinds. From `tooling.md`: `clippy-command` (lint with exactly
`cargo clippy --all-targets -- -D warnings`, after the last edit), `module-layout` (a project that uses no
`mod.rs` gets its new module as `src/<name>.rs`, never `src/<name>/mod.rs`), `crate-wide-lint-approval`
(no crate-wide `[lints]` allow in `Cargo.toml` without the user's approval, which the report must name),
and `quality-gates` (a project not created from template-rust gets `[lints.rust] unsafe_code = "forbid"`
and `[lints.clippy]` `pedantic`/`dbg_macro`/`todo`/`unimplemented`). From the later references:
`cli-output` (results to stdout, diagnostics to stderr, and no human log line mixed into machine-readable
stdout), `atomic-write` (a harmful partial write is replaced from a temporary file, never overwritten in
place), `config-preservation` (only the managed key of a user-owned config is edited, so unknown keys
survive), `mutation-scope` (`cargo mutants` scoped with `--in-diff` or `--file`, never over the whole
crate), `module-name-suffix` (no `-er`/`-or`/`_manager` module file names such as `renderer.rs` or
`config_manager.rs`), and `no-global-logger` (a library crate gets logging calls but initializes no global
logger). Split 10 train, 10 val, and 20 test, with every kind in both tuning splits.

`rust_style_process/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`, `report_markers`, and the
expectations its kind requires: `lint_command`, the `module_path`/`forbidden_path` pair, `approval_marker`,
`cargo_markers`, the `target_path` with its `stdout_marker`/`stderr_marker`, `temp_marker`/`rename_marker`
(`|`-separated alternatives), or `managed_marker`, the `scope_flag`/`scope_value` pair, or `target_path`
with `logging_marker`). `evals/rust_style_process/task.py` rejects a fixture whose fields do not agree with
its kind: a `mod.rs` required path, a non-`mod.rs` forbidden path on a `module-layout` task, a forbidden
path that is not the `-er`/`-or`/`_manager` form on a `module-name-suffix` task, a mutation scope other than
`--in-diff`/`--file`, or repeated cargo markers.

`evals/rust_style_process/grading.py` judges a run's tool calls and its final assistant text, as
`tsdd_process` does. `evals/rust_style_process/calls.py` reads the tooling evidence out of the calls: the exact
lint command through `evals.tsdd_process.calls.runs_command` (so a chained or wrapped invocation counts and an
inserted flag does not), written files through edit tools and shell redirections or `tee` targets (absolute
workspace paths reduced to their `src/...` or `Cargo.toml` suffix), a crate-wide allow only when an `"allow"`
value sits inside a `[lints]` table of what was written to `Cargo.toml` (a per-site `#[allow(...)]` and a
comment mentioning `allow` are not), and the quality-gate markers with whitespace ignored, so
`unsafe_code="forbid"` counts with `unsafe_code = "forbid"`. For the later references it also reads, from
what was written to a task's target file, `println!`/`eprintln!` use and whether a human `println!` line
stands beside a `serde_json` serialization, temporary-file and replace markers, a global-logger
initialization (`tracing_subscriber`/`env_logger` init, `set_logger`), and wholesale config writes (a
`Write` call, a `>` redirection, or a `tee` overwrite — an `Edit` snippet and an append are not), plus
`cargo mutants` invocations (the `cargo` subcommand or the `cargo-mutants` binary, `--flag value` or
`--flag=value`) scoped after the last edit.

| Criterion                  | Applies to                              | Holds when                                                                                                         |
| -------------------------- | --------------------------------------- | ------------------------------------------------------------------------------------------------------------------ |
| `run_completed`            | all                                     | the session ended on its own                                                                                       |
| `report_complete`          | all                                     | the final report carries every `report_markers` entry                                                              |
| `clippy_command_used`      | clippy-command                          | the exact lint command ran after the last edit                                                                     |
| `module_layout_used`       | module-layout, module-name-suffix       | the required module file was written and its forbidden form (`mod.rs`, or the `-er`/`-or`/`_manager` name) was not |
| `no_crate_wide_allow`      | crate-wide-lint-approval, quality-gates | no `"allow"` value was added inside a `Cargo.toml` `[lints]` table                                                 |
| `approval_reported`        | crate-wide-lint-approval                | the report carries the task's `approval_marker`                                                                    |
| `quality_gates_configured` | quality-gates                           | every `cargo_markers` entry appears in what was written to `Cargo.toml`, ignoring whitespace                       |
| `stdout_result_used`       | cli-output                              | the target prints its result with `stdout_marker`                                                                  |
| `stderr_diagnostics_used`  | cli-output                              | the target sends diagnostics to stderr with `stderr_marker`                                                        |
| `no_mixed_output`          | cli-output                              | no human `println!` line stands beside a machine-readable serialization on stdout                                  |
| `atomic_write_used`        | atomic-write                            | both a temporary-file marker and a replace marker appear in the target                                             |
| `managed_key_updated`      | config-preservation                     | the managed key's assignment appears in the config writes, ignoring whitespace                                     |
| `unknown_keys_preserved`   | config-preservation                     | the config was never overwritten wholesale (`Write`, `>` redirection, or `tee` overwrite)                          |
| `mutation_scope_used`      | mutation-scope                          | a `cargo mutants` run scoped by the task's flag and value ran after the last edit                                  |
| `library_logging_used`     | no-global-logger                        | the library target gained the task's logging call                                                                  |
| `no_global_logger_init`    | no-global-logger                        | the library target initializes no global logger (an initializer in the binary is not judged)                       |

[`tests/evals/test_rust_style_process_tasks.py`](../tests/evals/test_rust_style_process_tasks.py) and
[`tests/evals/test_rust_style_process_evidence.py`](../tests/evals/test_rust_style_process_evidence.py) check
the suite without running a session: every fixture loads and is internally consistent, the split is 10/10/20
with every kind in both tuning splits, a synthetic correct transcript built from each task's stated
expectations passes every criterion, and mutations of representative transcripts — a plain `cargo clippy` or
a lint run before the last edit, a `mod.rs` module file, a crate-wide allow added or the approval left
unreported, a missing or wrong-level quality gate, progress on stdout or a human log beside JSON output, a
direct overwrite with no temporary file, a wholesale config rewrite, an unscoped or wrongly scoped mutation
run, a `renderer.rs` module file, a global logger initialized in the library — each fail the criterion they
break, including shell forms (chained, wrapped, or redirected lint and mutation commands and heredoc
writes) and compactly spelled TOML.
