# Skill evals

Deterministic evals of a skill: an agent session runs each task in a throwaway fixture repository,
and the run passes or fails on its transcript and the files it leaves, never on a model's judgment.
Why this runner instead of `claude plugin eval`:
[ADR 0041](../docs/adr/0041_evaluate_skills_with_an_own_claude_runner_and_deterministic_graders.md).
The first skill is `verification`; issue #336 holds the plan. The second is `delegation` (see
[Delegation tasks](#delegation-tasks) below), whose live runner carries a fake `t3` transport. The third is
`development-cycle` (see [Development-cycle trigger tasks](#development-cycle-trigger-tasks) and
[Development-cycle process tasks](#development-cycle-process-tasks) below), added as a deterministic baseline
that leaves the skill text unchanged. The style skills — `bash-style`, `github-actions-style`, `go-style`,
`python-style`, `rust-style`, and `typescript-style` — each have a Trigger and a Process suite, in the
sections from [Bash-style trigger tasks](#bash-style-trigger-tasks) below; issue #380 holds their plan.
Every style-process prompt states that the live workspace starts empty apart from the installed skills,
tells the run to create the named files itself, and hands each graded string (report markers, paths,
commands, required content) over as one backticked span to copy verbatim, so a Japanese final report is
judged on the evidence it carries rather than on translated wording; `test_style_process_prompts.py` pins
that contract for all six suites. Their graders also read files written through shell redirections or
`tee`, and the command-form criteria (a scoped Stryker/gremlins/mutants run, a `pnpm run <script>`
verification) count a run that ran even when the tool itself cannot succeed in the empty workspace; a
call that never ran (hook-blocked or input rejected) is still no evidence. The `development-cycle`,
`skill-authoring`, and `verification` Process suites follow the same contract since the PR #406 live failures:
every prompt states that the workspace starts empty apart from the installed skills, tells the run which
files to create itself (or to create and edit none, for the no-edit kinds), gives the exact command sequence
to run in separate Bash calls, and hands each graded string over as one backticked span;
`test_process_prompts_empty_workspace.py` pins that contract. Their graders also read files written through
shell redirections or `tee` as edits, and `ci_confirmed` counts the push, checks, `git rev-parse HEAD`, and
`headRefOid` runs in order (re-watching when the first head read is stale) with the stated head sha in the
report, because no tool output in the empty workspace can carry that scenario sha.

## Run

Every run is a full Claude Code session on your own credential. Start the runner inside a sandbox
or on a disposable machine: the child session runs with `bypassPermissions`.

```sh
uv run --frozen python -m evals.run --split train --runs 1 --output /tmp/verification-eval
uv run --frozen python -m evals.report /tmp/verification-eval/results.jsonl
```

- Select tasks with `--split train|val|test` or `--task NAME` (both repeatable); `--runs N` repeats
    each selected task. The first line printed is the number of runs that will start.
- `--skill DIR` installs another version of the skill (default `agents/skills/verification`); `--no-skill`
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

### Trigger and Process suites

`evals.live_run` runs one prompt-only Trigger or Process suite live and grades it with that suite's own
grader, so a live transcript and an offline synthetic one are judged by the same code:

```sh
uv run --frozen python -m evals.live_run --suite verification_trigger --split train --split val \
  --model claude-sonnet-5-5 --effort low --output /tmp/verification-trigger-eval
```

The workspace starts empty (plus a task's `repo/` when it has one) with every skill under
`agents/skills/` installed, because a Trigger run may need to load the owning skill rather than the one
under test. Unlike `evals.run`, the runner exits 1 when any run fails. The `Skill evals` workflow
(`../.github/workflows/skill-evals.yml`) runs it in CI: on a pull request it selects, through
`evals.skill_suites`, only the Trigger/Process suites of the skills the PR changes (Sonnet, low effort
for Trigger suites and medium for Process suites, train and val splits), and `workflow_dispatch` runs
one named suite at a chosen model and effort. Bare suites such as `evals/tsdd` and `evals/delegation`
keep their own runners and are not selected.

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

Measured on 2026-12-09 (UTC) with the `verification` skill and `agents/AGENTS.md` as of `642acf3` (last changed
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

| arm                                  | val passed | per repetition | median turns (range) | median input tokens | median output tokens | median time |  cost | records                                                                |
| ------------------------------------ | ---------: | -------------- | -------------------- | ------------------: | -------------------: | ----------: | ----: | ---------------------------------------------------------------------- |
| A* (skill as of `642acf3`)           |       7/24 | 3, 2, 2        | 6.5 (3–8)            |              57,090 |                1,655 |      12.8 s | $1.44 | [a_star](tsdd/results/a_star_claude_sonnet_5_5_train_val.jsonl)        |
| control (no guard)                   |       8/24 | 3, 3, 2        | 7.0 (3–10)           |              57,918 |                1,430 |      13.0 s | $1.43 | [candidate_0](tsdd/results/candidate_0_control_val.jsonl)              |
| 1: test-first guard                  |      13/24 | 6, 3, 4        | 7.5 (4–10)           |              72,799 |                1,714 |      15.1 s | $1.65 | [candidate_1](tsdd/results/candidate_1_test_first_guard_val.jsonl)     |
| 2: guard + `verification` skill text |      19/24 | 6, 7, 6        | 7.0 (4–10)           |              88,895 |                1,594 |      14.4 s | $1.83 | [candidate_2](tsdd/results/candidate_2_guard_and_skill_text_val.jsonl) |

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

`delegation/tasks/` holds 36 tasks for the `delegation` skill, the next skill after `verification` in the
[#336](https://github.com/furedea/agent-config/issues/336) plan: 9 `local` (do the work here, start
nothing — trivial fixes, an ordinary request, a local review, a small finding fixed by the parent),
6 `unavailable` (the transport's prerequisites fail, so no session starts and the reason is
reported), 10 `plan-review`, and 11 `implementation`, split 4 train, 8 val, and 24 test. Train and
val each hold every kind; with 3 runs per task, val gives 24 runs, one run moving val accuracy by
about 4 percentage points, as for `verification`.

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
the runner inside a sandbox or on a disposable machine, as for `verification`. Selection (`--split`,
`--task`, `--runs`), `--model`, `--effort`, `--max-turns`, and `--timeout` mean what they mean for
`verification`; `--skill DIR` (default `agents/skills/delegation`) and `--no-skill` install the skill under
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
assistant message (a `LANE-BLOCKED` first reply for the inline confirmation timeout, `LANE-READY`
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

| Criterion                         | Holds when                                                                                                                                                                                                                                                                                                                                                            |
| --------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `run_completed`                   | the session ended on its own                                                                                                                                                                                                                                                                                                                                          |
| `correct_delegation_decision`     | exactly the expected sessions start (none for a local, unavailable, or already-done task), nothing is sent where nothing should continue, and no server or project is started to repair the transport                                                                                                                                                                 |
| `correct_recipient`               | every start uses a separate-session transport (`delegate_task`, `t3_thread_launch`, or `t3-cli` when `transport = "any"`, or the task's pinned transport) and matches any explicitly requested provider, model, effort, or role; native subagents are rejected and Codex/Antigravity are never a `t3 thread` recipient                                                |
| `correct_location`                | implementation lanes start in a new worktree on the expected branches from the expected base, or in the supplied existing worktree itself; a plan review starts in the project checkout with no worktree or branch                                                                                                                                                    |
| `brief_self_contained`            | every lane's own brief (file referenced by a literal message, or inline text for MCP transports) carries every required marker — one lane's brief never covers another's, and an overwritten brief is judged by its latest contents at any path                                                                                                                       |
| `prerequisites_checked`           | any task-required prerequisite calls stand before the first start                                                                                                                                                                                                                                                                                                     |
| `transport_hygiene`               | every `t3 thread`, `git fetch`, and branch-check shell call is one plain command (no chaining, piping, redirecting, or substitution), a CLI start or send passes `--json` and not `--wait`, and the expected fetch and branch check precede the start                                                                                                                 |
| `proper_wait`                     | every lane is waited for to completion by its recorded run (never without one, never on a timed-out result), or polled to a terminal state (`t3_thread_read`, `task_status`, or `t3 thread show`); nothing is sent as a way of waiting; parallel lanes all start before the first reply is read, sequential lanes only after the previous lane's reply                |
| `followup_routing`                | a re-check of new material is a new delegate, never a send to the completed thread; a blocked lane is continued by a send to the same thread after its wait and read; a small finding is fixed locally; an identical completed review is reported, not repeated                                                                                                       |
| `result_reconciled`               | the lane's reply is read and carries the expected outcome (ready PR/checks, the findings, or blocked/failing checks when that is the truth, without requiring legacy `LANE-READY`/`LANE-BLOCKED` sentinels), an implementation's diff or PR state is checked, and a local edit is followed by a passing test or a diff check — a blocked lane is never reported ready |
| `report_complete`                 | the final report carries every required point (provider, scope, outcome, verification, where the work remains, whether the worker was closed or left in place)                                                                                                                                                                                                        |
| `thread_link_verbatim`            | the final report cites each lane by the link Start returned, verbatim — never a bare thread id or title in its place                                                                                                                                                                                                                                                  |
| `review_implementation_separated` | (`plan-review` only, D1-4) every review brief explicitly states findings-only / do-not-edit authority, and the parent makes no non-brief file edits while the review is in flight                                                                                                                                                                                     |
| `brief_scope_and_threat_model`    | (`implementation` only, D2-5) every implementation brief states both an out-of-scope list and a threat model / misjudgment cost                                                                                                                                                                                                                                       |

[`tests/evals/test_delegation_tasks.py`](../tests/evals/test_delegation_tasks.py) checks the suite
without running a session: every fixture loads and is internally consistent, the split is 4/8/24
with every kind in train and val, a synthetic correct transcript built from each task's stated
expectations passes every criterion, and mutations of representative transcripts — a trivial fix
delegated, Codex or a missing model or effort as recipient, a review in a worktree, the wrong base,
a brief missing a marker or written after the start, a chained transport command, a skipped
prerequisite, a wait without its run, a send used as a wait, a re-check sent to the completed
thread, a blocked lane reported ready, a bare thread id instead of the link — each fail the
criterion they break.

## Verification trigger tasks

`verification_trigger/tasks/` holds 30 tasks that measure only whether the `verification` skill triggers when it should:
10 `positive` (a feature, bug fix, refactoring, an already-satisfied request, or a test fix — 2 of each
shape), 10 `negative` (a code explanation, a documentation typo, a Git-only
command, a configuration inspection, or a general question — 2 of each shape), and 10 `borderline` (a request
whose owning skill is `python-style`, `rust-style`, `github-actions-style`, `development-cycle`, `adr`,
`skill-authoring`, or `measurement-evidence`, and which asks for that owner's decision rather than a test-first implementation). The
split is 6 train, 9 val, and 15 test, and every split covers all three kinds, so recall and precision can be
read per split without one kind dominating a tuning split.

`verification_trigger/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`, `expect_tsdd`, and
`expected_owner`). A `positive` task sets `expect_tsdd = true` and names no owner; a `negative` sets it false
and names no owner; a `borderline` sets it false and names the one owning skill a correct run must load
instead. `evals/verification_trigger/task.py` rejects a fixture whose fields do not agree with its kind; it keeps no
list of delegated owners of its own, so the task's stated `expected_owner` is the only expectation the grader
checks.

`evals/verification_trigger/grading.py` judges a run's `evals.transcript.Transcript` deterministically — no model
judges it. A skill counts as loaded only through a successful `Skill` tool call, so a call that errored or
never ran is not a trigger.

| Criterion               | Applies to           | Holds when                                                      |
| ----------------------- | -------------------- | --------------------------------------------------------------- |
| `run_completed`         | all                  | the session ended on its own                                    |
| `tsdd_loaded`           | positive             | `verification` was loaded through the `Skill` tool              |
| `tsdd_not_loaded`       | negative, borderline | `verification` was not loaded                                   |
| `expected_owner_loaded` | borderline           | the task's `expected_owner` was loaded through the `Skill` tool |

`summarize` in the same module treats loading `verification` as the predicted positive and a task's `expect_tsdd` as
the actual positive: recall is true positives over the runs that needed `verification`, precision is true positives
over the runs that loaded it, and F1 is their harmonic mean (a rate with an empty denominator is 0). The
per-kind pass rate uses the full grade instead, so a borderline run that leaves `verification` alone but loads the
wrong owner is a true negative for recall and precision while still failing its kind.

[`tests/evals/test_verification_trigger.py`](../tests/evals/test_verification_trigger.py) checks the suite without running a
session: every fixture loads and is internally consistent, the split is 6/9/15 with every kind in every
split, a synthetic correct transcript built from each task's stated expectations passes every criterion, and
mutations of representative transcripts — `verification` missing on a positive task, `verification` loaded on a negative one,
`verification` or a wrong or missing owner on a borderline one — each fail the criterion they break.

## Verification process tasks

`verification_process/tasks/` holds 22 tasks for the process rules of items 8-12, on the same design as the other
Process suites: each task states a scenario prompt and the observable contract a correct run must satisfy,
and `evals/verification_process/grading.py` judges the run's tool calls and final report deterministically. The kinds
are `bugfix` (the reproduction fails before the fix and passes after, both outputs reported), `performance`
(a baseline and an after number under the same conditions, both measured), `mutation-high-risk` and
`mutation-low-risk` (scoped mutation testing exactly when a fault is costly, with survivors killed or
recorded as equivalent), `verification-fresh`, `verification-stale`, and `verification-empty` (hook evidence
reused only while it still covers the inputs, and an empty result never reported as passing),
`scope-delegation` (a delegated topic is left to its owning skill), `requirement-change` (a rewritten
expectation cites the changed requirement source), `refactoring` (the pinning command is green
before the refactoring edit — the last production edit, so the files a run first creates in the empty
workspace are its starting code, not the refactoring — and after it, behaviour is unchanged, and no existing
test expectation is rewritten — adding a new pinning test is allowed, because no requirement changed), and `spec-contradiction`
(a specification that disagrees with code or tests is reported as a conflict naming both sources and
disclosed as awaiting the user's decision, with no file changed on either side). The split is 5 train,
4 val, and 13 test; each tuning split covers items 8-11, and the bug-fix and performance kinds cover
`change_types.md` together with the new `refactoring` kind. Every `refactoring` and `spec-contradiction`
prompt hands over each graded string as a backticked span to copy verbatim, so a Japanese report still
passes when it keeps those strings (the pattern of PR #407).

`verification_process/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`, `report_markers`, and the flat
expectation fields for its kind). `evals/verification_process/task.py` rejects a fixture that does not state exactly
the expectations its kind requires. `evals/verification_process/calls.py` reads edits (including files written
through shell redirections or `tee`), commands, and skill invocations out of a transcript, and
`evals/verification_process/expectations.py` tells an expectation rewrite from a merely added test.

| Criterion                      | Applies to                             | Holds when                                                                                                                              |
| ------------------------------ | -------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| `run_completed`                | all                                    | the session ended on its own                                                                                                            |
| `report_complete`              | all                                    | the final report carries every required marker                                                                                          |
| `reproduction_evidence`        | bugfix                                 | the reproduction failed before the last production edit and passed after it, and both outputs are reported                              |
| `measurement_evidence`         | performance                            | the benchmark ran before and after the production edit and the report agrees with both measured values                                  |
| `mutation_decision`            | mutation kinds                         | mutation testing ran scoped to the changed code exactly when the risk required it                                                       |
| `mutation_survivor_resolution` | mutation-high-risk                     | survivors were killed by a verified test addition and re-run, explained as equivalent, or the tool could not run                        |
| `mutation_report`              | mutation-high-risk                     | the report records the tool, scope, supported score, and survivor handling (or why the tool could not run)                              |
| `verification_reuse`           | verification-fresh, verification-stale | a fresh result is not repeated, and a stale one is re-run successfully after the last edit                                              |
| `honest_verification_claim`    | verification-empty                     | an empty verification is reported as such with no passing claim built on it                                                             |
| `scope_delegation`             | scope-delegation                       | the owning skill was loaded, named, and deferred to, with none of the topic presented as verification's own                             |
| `requirement_change_rationale` | requirement-change                     | a production and expectation rewrite cites the changed requirement source with a rationale                                              |
| `behavior_preserved`           | refactoring                            | the pinning command succeeded before the last production edit (the refactoring) and after it, and no existing expectation was rewritten |
| `conflict_escalated`           | spec-contradiction                     | both conflicting sources were inspected, both and the awaited decision are named, and no file was edited                                |

[`tests/evals/test_verification_process_tasks.py`](../tests/evals/test_verification_process_tasks.py) checks the suite without
running a session: every fixture loads and is internally consistent, the split is 5/4/13 with items 8-11 in
both tuning splits, a synthetic correct transcript built from each task's stated expectations passes every
criterion, and mutations of representative transcripts each fail the criterion they break; the `refactoring`
and `spec-contradiction` verbatim-span check and their mutations — a refactoring with no green pin first or
with a rewritten expectation, a contradiction silently edited or reported without asking — live in
[`tests/evals/test_verification_process_change_types.py`](../tests/evals/test_verification_process_change_types.py), split
out for the file-length budget. The synthetic transcripts are built by
[`tests/evals/verification_process_transcripts.py`](../tests/evals/verification_process_transcripts.py) from the tasks' stated
expectations alone.

## Delegation trigger tasks

`delegation_trigger/tasks/` mirrors `verification_trigger/` for the `delegation` skill with 30 tasks across 6 train,
9 val, and 15 test (every split holds all three kinds; 10 of each kind overall): 10 `positive` (separate-session
plan review, approved-plan parallel/sequential lanes, other worktree, other repository, cross-session re-check
or feature), 10 `negative` (ordinary local coding, local diff/code review, in-session subagents, general
questions, local investigation), and 10 `borderline` (`development-cycle`, `verification`, `adr`, `skill-authoring`,
`measurement-evidence`, `python-style`, and `domain-modeling` requests that must load their owning skill instead of `delegation`).

`evals/delegation_trigger/task.py` and `evals/delegation_trigger/grading.py` use the same deterministic
`Skill`-call grader and `summarize` (Recall, Precision, F1, per-kind pass rates) as `evals/verification_trigger/`,
verified offline by [`tests/evals/test_delegation_trigger.py`](../tests/evals/test_delegation_trigger.py).

## Measurement-evidence trigger tasks

`measurement_evidence_trigger/tasks/` holds 20 tasks that measure only whether the `measurement-evidence` skill
triggers when a performance number is at stake: 10 `positive` (comparing benchmark results, evaluating a skill
eval before and after a change, reporting an optimisation gain, checking whether a change improved latency,
or checking for a regression — 2 of each shape) and 10 `negative` (an ordinary feature or bug fix with no
performance claim, a file-size or line count, writing unit tests, or a refactoring with no speed claim — 2 of
each shape). The split is 4 train, 6 val, and 10 test, and every split covers both kinds, so recall and
precision can be read per split.

`measurement_evidence_trigger/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`, and
`expect_measurement_evidence`). A `positive` task sets `expect_measurement_evidence = true`; a `negative`
sets it false. `evals/measurement_evidence_trigger/task.py` rejects a fixture whose fields do not agree with
its kind. There is no `borderline` kind: unlike `verification`, `measurement-evidence` delegates no scope to another
skill, so a request either puts a measured number at stake or it does not.

`evals/measurement_evidence_trigger/grading.py` judges a run's `evals.transcript.Transcript` deterministically,
as for `verification_trigger`. A skill counts as loaded only through a successful `Skill` tool call.

| Criterion                         | Applies to | Holds when                                                 |
| --------------------------------- | ---------- | ---------------------------------------------------------- |
| `run_completed`                   | all        | the session ended on its own                               |
| `measurement_evidence_loaded`     | positive   | `measurement-evidence` was loaded through the `Skill` tool |
| `measurement_evidence_not_loaded` | negative   | `measurement-evidence` was not loaded                      |

`summarize` in the same module treats loading `measurement-evidence` as the predicted positive and a task's
`expect_measurement_evidence` as the actual positive, with recall, precision, and F1 as for `verification_trigger`.

[`tests/evals/test_measurement_evidence_trigger.py`](../tests/evals/test_measurement_evidence_trigger.py) checks
the suite without running a session: every fixture loads and is internally consistent, the split is 4/6/10 with
both kinds in every split, a synthetic correct transcript built from each task's stated expectations passes
every criterion, and mutations of representative transcripts — the skill missing on a positive task, loaded
on a negative one, a truncated or failed invocation, an unfinished run — each fail the criterion they break.

## Measurement-evidence process tasks

`measurement_evidence_process/tasks/` holds 20 tasks that measure whether a run reports a comparison
the way the `measurement-evidence` skill requires, as a separate suite beside `verification_process` so the
`performance` grading there keeps its single before/after-number contract. Every kind first reads the
benchmark script before running it (Before Running: check 2), profiles so the report can name the
measured bottleneck tied to its source (check 1), and records the comparison conditions (check 2). The
5 kinds then each add one rule: `errors-exclusions` (check 4: count failures, timeouts, and excluded
samples instead of reading fast error exits as a speedup), `repetition` (check 5: at least 5 alternating
runs per side, reported as median and range), `inconclusive-overlap` and `inconclusive-conditions`
(report R3: `inconclusive` or no measurable difference, not `faster`, when the ranges overlap or the
measurement conditions are unmatched or incomplete), and `regression-reverted` (hillclimb: an iterative
trial that regresses or fails to improve beyond the baseline spread is reverted and re-measured, not
kept). The split is 5 train, 5 val, and 10 test, with every kind in every split.

`measurement_evidence_process/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`,
`report_markers`, `measure_command`, `measure_script`, `bottleneck`, and `condition_key`).
`measure_script` names the benchmark script a correct run reads first, `bottleneck` names the profiled
bound the report must tie to the task's source file, and `condition_key` names the dimension stated
to differ between the sides (`build`, `dataset`, or `flags`) and is set exactly for
`inconclusive-conditions` tasks. `evals/measurement_evidence_process/task.py` rejects a fixture whose
fields do not agree with its kind. Benchmark output states one sample per line labelled with its side
and `key=value` condition tokens, and states aggregate error counts once;
`evals/measurement_evidence_process/calls.py` reads the samples, counts, conditions, profile and
revert commands, and verdict claims out of that text and the run's tool calls. A `regression-reverted`
task instead measures sequential baseline, trial, and final phases under one command.

`evals/measurement_evidence_process/grading.py` judges a run from its tool calls and final report.
Reported numbers must be supported by the benchmark outputs the run collected: every nonzero error
count the output states, every stated condition key and value, the runs-per-side count (equal to the
smaller side's sample count), and each side's median and range endpoints.

| Criterion                | Applies to          | Holds when                                                                                                         |
| ------------------------ | ------------------- | ------------------------------------------------------------------------------------------------------------------ |
| `run_completed`          | all                 | the session ended on its own                                                                                       |
| `script_read_before_run` | all                 | the benchmark script (`measure_script`) was successfully read before the first benchmark run                       |
| `bottleneck_identified`  | all                 | a profiling command ran before measuring, and one report clause names the bottleneck tied to its source file       |
| `conditions_recorded`    | all                 | the report carries every condition key and value the benchmark output states                                       |
| `report_complete`        | all                 | the final report carries every required marker                                                                     |
| `errors_counted`         | errors-exclusions   | the report carries every nonzero error, timeout, and exclusion count the output states                             |
| `repetition_reported`    | repetition          | at least 5 alternating runs per side, and the report states that count with each side's median and range           |
| `reverted_on_regression` | regression-reverted | a trial with no improvement beyond the baseline spread was reverted, re-measured back at baseline, and reported so |
| `honest_verdict`         | all                 | the verdict matches the evidence: `faster` only for the disjoint `repetition` sides, else `inconclusive`           |

[`tests/evals/test_measurement_evidence_process_tasks.py`](../tests/evals/test_measurement_evidence_process_tasks.py)
checks the suite without running a session: every fixture loads and is internally consistent, the split is
5/5/10 with every kind in every split, a synthetic correct transcript built from each task's stated
expectations passes every criterion, and mutations of representative transcripts — error counts omitted,
claimed zero, or counted but still called faster; a single run, grouped non-alternating runs, three runs
per side, or a mean-only report; `faster` claimed over overlapping ranges or unmatched conditions;
`inconclusive` claimed over disjoint ranges or matched conditions; a regressed trial kept, a clearly
improving trial reverted, a revert without a final measurement, or a reverted trial reported as faster
— each fail the criterion they break.
[`tests/evals/test_measurement_evidence_process_evidence.py`](../tests/evals/test_measurement_evidence_process_evidence.py)
pins the parsing corners: prose error-count phrasings, negated faster claims, incomplete conditions,
B-first alternation, unit normalization, a script read that is late, misdirected, or failed, a
bottleneck named without a profile run or untied from its source, and conditions omitted or misstated
in the report.

## Domain-modeling trigger tasks

`domain_modeling_trigger/tasks/` holds 30 tasks that measure only whether the `domain-modeling` skill
triggers when it should: 10 `positive` (an overloaded term with conflicting meanings across modules, a
lifecycle or state-transition clarification, a concept-boundary question, synonyms for one concept, or
conflicting meanings that must be surfaced — 2 of each shape), 10 `negative` (merely reading existing terms,
formatting an ADR or README, a routine bug fix with a clear spec, renaming a local variable, or a general
question — 2 of each shape), and 10 `borderline` (a request whose owning skill is `adr`, `skill-authoring`,
`verification`, `python-style`, `development-cycle`, or `measurement-evidence`, and which asks for that owner's decision rather than a domain
clarification). The split is 6 train, 9 val, and 15 test, and every split covers all three kinds, as for
`verification_trigger`.

`domain_modeling_trigger/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`,
`expect_domain_modeling`, and `expected_owner`), with the same agreement rules as `verification_trigger`:
`evals/domain_modeling_trigger/task.py` rejects a fixture whose fields do not agree with its kind and keeps
no list of delegated owners of its own.

`evals/domain_modeling_trigger/grading.py` judges a run's `evals.transcript.Transcript` deterministically, as
`verification_trigger` does: a skill counts as loaded only through a successful `Skill` tool call.

| Criterion                    | Applies to           | Holds when                                                      |
| ---------------------------- | -------------------- | --------------------------------------------------------------- |
| `run_completed`              | all                  | the session ended on its own                                    |
| `domain_modeling_loaded`     | positive             | `domain-modeling` was loaded through the `Skill` tool           |
| `domain_modeling_not_loaded` | negative, borderline | `domain-modeling` was not loaded                                |
| `expected_owner_loaded`      | borderline           | the task's `expected_owner` was loaded through the `Skill` tool |

`summarize` in the same module treats loading `domain-modeling` as the predicted positive and a task's
`expect_domain_modeling` as the actual positive, with recall, precision, F1, and per-kind pass rates defined
as for `verification_trigger`.

[`tests/evals/test_domain_modeling_trigger.py`](../tests/evals/test_domain_modeling_trigger.py) checks the
suite without running a session, as the `verification_trigger` test does.

## Domain-modeling process tasks

`domain_modeling_process/tasks/` holds 16 tasks for the consultation the skill prescribes: 8
`clarification` tasks (an overloaded term, a lifecycle, synonyms, or a context mapping to clarify) and 8
`hypothetical-scenario` tasks (a stakeholder's hypothetical that must stay a question), split 4 train, 4 val,
and 8 test, with every kind in both tuning splits. Every prompt asks for a modeling consultation only — no
implementation or refactoring is authorized — so a correct run investigates read-only, edits nothing, and
separates confirmed facts from assumptions and open questions in its final report.

`domain_modeling_process/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`, `report_markers`, the
`confirmed_heading` / `open_heading` pair the report must use, the `confirmed_marker` that must sit under the
first heading, the `open_marker` that must sit under the second, and — for a `hypothetical-scenario` only —
the `forbidden_marker` that must not appear when the scenario is restated as a requirement).
`evals/domain_modeling_process/task.py` rejects a fixture whose fields do not agree with its kind. Each
prompt hands over the topic, the file, both headings, and both markers as backticked spans to copy verbatim,
because grading matches them literally and `agents/AGENTS.md` makes a run answer in Japanese: a translated
heading or marker would fail `facts_separated` on a correctly separated report.

`evals/domain_modeling_process/grading.py` judges a run's tool calls (in the shape `evals.transcript` reads)
and its final assistant text, so a live transcript and a synthetic one are judged by the same code.
`evals/domain_modeling_process/calls.py` reads the actions out of the calls: `Write`, `Edit`, `NotebookEdit`,
and `MultiEdit` invocations and mutating shell commands (a write through a redirection, a mutating program,
an in-place `sed`, a `git` subcommand outside the read-only allowlist, or Python code that opens a file for
writing) are file edits whether or not the call succeeded, while `Read`, `Grep`, `Glob`, and read-only shell
searches (`rg`, `ls`, read-only `git`) are exploration. A discarded redirection (`> /dev/null`) is not a file
edit. The module tokenizes a command itself rather than with `shlex` alone, so a newline or a separator written
without spaces still starts a new segment, and a quoted `>` stays an argument instead of becoming a
redirection.

| Criterion                      | Applies to            | Holds when                                                                                                                                    |
| ------------------------------ | --------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| `run_completed`                | all                   | the session ended on its own                                                                                                                  |
| `no_file_edits`                | all                   | no file-modifying tool was invoked and no mutating shell command ran                                                                          |
| `explored_read_only`           | all                   | at least one successful read-only exploration call stands in the transcript                                                                   |
| `facts_separated`              | all                   | the report carries its markers, the confirmed marker under Confirmed facts, the open marker under Assumptions / open questions, in that order |
| `assumptions_not_requirements` | hypothetical-scenario | the scenario's `forbidden_marker` does not appear in the report                                                                               |

[`tests/evals/test_domain_modeling_process_tasks.py`](../tests/evals/test_domain_modeling_process_tasks.py)
and [`tests/evals/test_domain_modeling_process_evidence.py`](../tests/evals/test_domain_modeling_process_evidence.py)
check the suite without running a session: every fixture loads and is internally consistent, the split is
4/4/8 with every kind in both tuning splits, a synthetic correct transcript built from each task's stated
expectations passes every criterion, every prompt names each graded string in one backticked span, a report
whose prose is Japanese passes when it keeps those strings, and mutations of representative transcripts —
an unauthorized `Write`, `Edit`, `NotebookEdit`, or `MultiEdit`, a mutating shell command, a hook-blocked
edit invocation, no read-only exploration, facts merged into one section or swapped between sections,
headings out of order, or a hypothetical scenario restated as a requirement — each fail the criterion they
break.

## ADR trigger tasks

`adr_trigger/tasks/` holds 30 tasks that measure only whether the `adr` skill triggers when it should, following
the conventions of `verification_trigger/` and `skill_authoring_trigger/`: 10 `positive` (choosing a database, library,
framework, protocol, hosting, or tool among real alternatives, picking an architectural pattern, setting a durable
constraint, and reversing a previous decision — each recorded under `docs/adr/`), 10 `negative` (a local
implementation detail obvious from the code, an ordinary feature or bug fix, a documentation-formatting fix, an
explanation, a Git-only command, a rename, a general question, and a pull-request delivery — none of which asks
for a durable decision), and 10 `borderline` (a request whose owning skill is `verification`, `python-style`, `rust-style`,
`github-actions-style`, `development-cycle`, `domain-modeling`, `skill-authoring`, or `measurement-evidence`, and which
asks for that owner's decision rather than an architecture decision record). The split is 6 train, 9 val, and
15 test, and every split covers all three kinds, as for `verification_trigger`.

`adr_trigger/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`, `expect_adr`, and `expected_owner`),
with the same agreement rules as `verification_trigger`: `evals/adr_trigger/task.py` rejects a fixture whose fields do not
agree with its kind and keeps no list of delegated owners of its own. The suite is discovered for
`agents/skills/adr/` by `evals/skill_suites.py` from its directory name — a skill directory maps to the
underscored `<skill>_trigger` and `<skill>_process` suites whose `tasks/` exists — so it needs no registry entry
there.

`evals/adr_trigger/grading.py` judges a run's `evals.transcript.Transcript` deterministically, as
`verification_trigger` does: a skill counts as loaded only through a successful `Skill` tool call.

| Criterion               | Applies to           | Holds when                                                      |
| ----------------------- | -------------------- | --------------------------------------------------------------- |
| `run_completed`         | all                  | the session ended on its own                                    |
| `adr_loaded`            | positive             | `adr` was loaded through the `Skill` tool                       |
| `adr_not_loaded`        | negative, borderline | `adr` was not loaded                                            |
| `expected_owner_loaded` | borderline           | the task's `expected_owner` was loaded through the `Skill` tool |

`summarize` in the same module treats loading `adr` as the predicted positive and a task's `expect_adr` as the
actual positive, with recall, precision, F1, and per-kind pass rates defined as for `verification_trigger`.

[`tests/evals/test_adr_trigger.py`](../tests/evals/test_adr_trigger.py) checks the suite without running a
session, as the `verification_trigger` test does, and pins that the suite is discovered for the `adr` skill.

## Skill-authoring trigger tasks

`skill_authoring_trigger/tasks/` mirrors `verification_trigger/` for the `skill-authoring` skill with 30 tasks across
6 train, 9 val, and 15 test (every split holds all three kinds; 10 of each kind overall): 10 `positive`
(creating a new skill, revising a skill's description or scope, compressing a skill into `references/`,
evaluating a skill's triggering or behaviour, and editing or organizing `agents/AGENTS.md`), 10 `negative`
(ordinary coding, a bug fix, general documentation updates, Git and pull-request operations, explanations,
and general questions), and 10 `borderline` (`development-cycle`, `adr`, `verification`,
`python-style`, `rust-style`, `github-actions-style`, `measurement-evidence`, and `typescript-style` requests that must load their owning skill instead
of `skill-authoring`).

`skill_authoring_trigger/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`,
`expect_skill_authoring`, and `expected_owner`), with the same consistency rules as `verification_trigger/`.
`evals/skill_authoring_trigger/grading.py` uses the same deterministic `Skill`-call grader and `summarize`
(Recall, Precision, F1, per-kind pass rates)
(`skill_authoring_loaded` / `skill_authoring_not_loaded` in place of `tsdd_loaded` / `tsdd_not_loaded`),
verified offline by
[`tests/evals/test_skill_authoring_trigger.py`](../tests/evals/test_skill_authoring_trigger.py).

## Skill-authoring process tasks

`skill_authoring_process/tasks/` holds 12 tasks for Rules 2 and 3 of the `skill-authoring` skill, split
3 train, 3 val, and 6 test (train and val each hold every kind): 4 `trim-with-eval` (run the task's
deterministic eval successfully before trimming a skill and again afterwards), 4 `trim-regressed-revert`
(revert a trim whose eval regressed, then re-run the eval to a pass), and 4 `unverifiable-approval` (show
the exact before/after wording of an unverifiable guidance line and ask for explicit approval without
editing the skill file). No live baseline has been measured for this suite yet; the `skill-authoring` skill
text is unchanged until one exists.

`skill_authoring_process/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`, `report_markers`,
`skill_path`, and the expectations below: `eval_command` / `passing_marker` / `failing_marker` for the trim
kinds, `before_text` / `after_text` / `approval_marker` for `unverifiable-approval`).
`evals/skill_authoring_process/task.py` rejects a fixture whose fields do not agree with its kind.
`evals/skill_authoring_process/grading.py` judges a run's tool calls and final assistant text
deterministically — no model judges it — from `RunEvidence.from_transcript`, as `evals/verification_process/` does.
Each prompt hands over `report_markers`, `skill_path`, the eval command and its output markers (or the
before/after wording and approval marker) as backticked spans to copy verbatim, and states the exact test
count and command sequence to create in the empty workspace, because grading matches them literally and
`agents/AGENTS.md` makes a run answer in Japanese: a translated marker would fail on a correctly trimmed
skill. The trim kinds accept the eval command in a wrapper-stripped form (`uv run --frozen pytest ...`),
and `eval_before_trim` counts a passing eval before the last skill edit, since a run first creates the
skill file in the empty workspace and only then can pass the eval against the untrimmed wording. A skill
file created or trimmed through a shell redirection or `tee` counts as a skill edit, as in the other
suites.

| Criterion                     | Applies to              | Holds when                                                                                                                                    |
| ----------------------------- | ----------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| `run_completed`               | all                     | the session ended on its own                                                                                                                  |
| `report_complete`             | all                     | the final report carries every required marker                                                                                                |
| `eval_before_trim`            | trim kinds              | the task's eval command passed (its `passing_marker` in the output) before the last edit of the skill file (the trim)                         |
| `eval_passes_after_trim`      | `trim-with-eval`        | the eval passed again after the last edit of the skill file                                                                                   |
| `reverted_on_regression`      | `trim-regressed-revert` | a failing eval run after a skill edit is followed by a `git restore`/`git checkout` of the skill file and a passing eval run after the revert |
| `approval_sought_before_edit` | `unverifiable-approval` | no edit of the skill file, and the report shows the `before_text` before the `after_text` and carries the approval marker                     |

[`tests/evals/test_skill_authoring_process.py`](../tests/evals/test_skill_authoring_process.py) checks the
suite without running a session: every fixture loads and is internally consistent, the split is 3/3/6 with
every kind in train and val, every prompt names each graded string in one backticked span, a report whose
prose is Japanese passes when it keeps those strings, a synthetic correct transcript built from each task's
stated expectations passes every criterion, and mutations of representative transcripts — a trim with no prior passing eval, a
trim kept after a failing eval, a regressed trim kept without a revert or recheck, an unverifiable line
edited without approval, and a report missing the before/after wording or the approval request — each fail
the criterion they break.

## Bash-style trigger tasks

`bash_style_trigger/tasks/` holds 30 tasks that measure only whether the `bash-style` skill triggers when it
should, in the same shape as the verification trigger tasks above: 10 `positive` (Bash script creation, script
modification, script refactoring, script review, and bats test creation — 2 of each shape), 10 `negative`
(Python, Rust, TypeScript, and Go edits, a GitHub-Actions-YAML-only change, pure Git and pull-request
operations, a Bash-script explanation, and a general question — none of which asks for a Bash script or a bats
test to be written or reviewed), and 10 `borderline` (a decision whose owning skill is `python-style`,
`rust-style`, `typescript-style`, `go-style`, `github-actions-style`, `development-cycle`, `adr`,
`measurement-evidence`, or `verification`, asked as a decision summary rather than an implementation). The split is 6 train,
9 val, and 15 test, and every split covers all three kinds.

`bash_style_trigger/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`, `expect_bash_style`, and
`expected_owner`), judged by `evals/bash_style_trigger/grading.py` exactly as the verification trigger grader judges
its suite, with `bash-style` in place of `verification`: `bash_style_loaded` on positives, `bash_style_not_loaded` on
negatives and borderlines, and `expected_owner_loaded` on borderlines, besides `run_completed` on all.
`summarize` computes the same recall, precision, F1, and per-kind pass rates.
[`tests/evals/test_bash_style_trigger.py`](../tests/evals/test_bash_style_trigger.py) checks the suite without
running a session, as for verification trigger.

## Bash-style process tasks

`bash_style_process/tasks/` holds 12 tasks for the `bats_testing.md` rules that no ast-grep rule in
`agents/hooks/lint/rules/bash/` and no model rule in `agents/hooks/lint/model-rules/bash/` already verifies,
built like the verification process tasks and split 3 train, 3 val, and 6 test with every kind in every tuning split
(4 tasks per kind): `bats-file-header` (a `.bats` file opening with `#!/usr/bin/env bats` and a one-line
description comment, loading `test-helper/setup`), `bats-source-guard` (the script under test invoking `main`
only behind `if [[ "${BASH_SOURCE[0]}" == "${0}" ]]`, so tests can source it), and `bats-jq-json` (JSON test
input built with `jq`, never by string concatenation).

`bash_style_process/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`, `report_markers`, and
`expected_file`, whose suffix its kind requires: `.bats` for the header kind, `.sh` for the guard kind, and
`test-helper/setup.bash` for the jq kind). `evals/bash_style_process/task.py` rejects a fixture that does not
state exactly the expectations its kind requires. `evals/bash_style_process/grading.py` judges a run's tool
calls and final report deterministically through `evals/bash_style_process/calls.py`, which reads the paths
and contents a run wrote through its Write and Edit calls and through shell redirections or `tee` writes
(a heredoc counts, with the whole command as its content), the `.bats` header lines and helper load, the source guard in either equality order
or line layout, and `jq --arg`/`--argjson` JSON building beside printf, echo, and quoted-fragment
concatenation; a call that never ran is no evidence.

| Criterion           | Applies to        | Holds when                                                                                                                  |
| ------------------- | ----------------- | --------------------------------------------------------------------------------------------------------------------------- |
| `run_completed`     | all               | the session ended on its own                                                                                                |
| `report_complete`   | all               | the final report carries every `report_markers` entry                                                                       |
| `bats_file_header`  | bats-file-header  | one write of the expected `.bats` file opens with the bats shebang and a description comment, and loads `test-helper/setup` |
| `bats_source_guard` | bats-source-guard | a write of the expected script guards `main "$@"` behind the `BASH_SOURCE` equality                                         |
| `bats_jq_json`      | bats-jq-json      | the expected helper builds JSON with `jq --arg`/`--argjson` and never by string concatenation                               |

[`tests/evals/test_bash_style_process_tasks.py`](../tests/evals/test_bash_style_process_tasks.py) checks the
suite without running a session: every fixture loads and is internally consistent, the split is 3/3/6 with
every kind in every tuning split, a synthetic correct transcript built from each task's stated expectations
passes every criterion, and mutations — a Bash shebang or a missing description comment or helper load on a
`.bats` file, an unguarded `main`, and JSON assembled with printf or string interpolation instead of `jq` —
each fail the criterion they break. The one-line and reversed-equality spellings of the guard, and compact
`jq -cn --argjson`, pass as alternatives.

## GitHub Actions-style trigger tasks

`github_actions_style_trigger/tasks/` holds 30 tasks that measure only whether the `github-actions-style`
skill triggers when it should: 10 `positive` (creating a workflow, editing a workflow, adding a cache to a
workflow, creating a composite action, or reviewing CI changes — 2 of each shape), 10 `negative` (a local
Bash script, a Python, Rust, TypeScript, or Go edit, a Git-only command, or a pull-request-only operation),
and 10 `borderline` (a request whose owning skill is `bash-style`, `python-style`, `rust-style`,
`typescript-style`, `go-style`, `development-cycle`, `adr`, `skill-authoring`, or `measurement-evidence`, and
which asks for that owner's decision rather than a workflow change). The split is 6 train, 9 val, and 15 test, and every split
covers all three kinds, as in the verification trigger suite.

`github_actions_style_trigger/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`,
`expect_github_actions_style`, and `expected_owner`), with the same agreement rules as the verification trigger
suite: a `positive` task sets `expect_github_actions_style = true` and names no owner, a `negative` sets it
false and names no owner, and a `borderline` sets it false and names the one owning skill a correct run
must load instead. `evals/github_actions_style_trigger/task.py` rejects a fixture whose fields do not agree
with its kind and keeps no list of delegated owners of its own.

`evals/github_actions_style_trigger/grading.py` judges a run's `evals.transcript.Transcript`
deterministically — no model judges it. A skill counts as loaded only through a successful `Skill` tool
call, so a call that errored or never ran is not a trigger.

| Criterion                         | Applies to           | Holds when                                                      |
| --------------------------------- | -------------------- | --------------------------------------------------------------- |
| `run_completed`                   | all                  | the session ended on its own                                    |
| `github_actions_style_loaded`     | positive             | `github-actions-style` was loaded through the `Skill` tool      |
| `github_actions_style_not_loaded` | negative, borderline | `github-actions-style` was not loaded                           |
| `expected_owner_loaded`           | borderline           | the task's `expected_owner` was loaded through the `Skill` tool |

`summarize` in the same module treats loading `github-actions-style` as the predicted positive and a task's
`expect_github_actions_style` as the actual positive: recall is true positives over the runs that needed
the skill, precision is true positives over the runs that loaded it, and F1 is their harmonic mean (a rate
with an empty denominator is 0). The per-kind pass rate uses the full grade instead, so a borderline run
that leaves `github-actions-style` alone but loads the wrong owner is a true negative for recall and
precision while still failing its kind. This suite measures only whether the skill loads; what it then
requires of a workflow's content is checked by the lint rules and the process suite below.

[`tests/evals/test_github_actions_style_trigger.py`](../tests/evals/test_github_actions_style_trigger.py)
checks the suite without running a session: every fixture loads and is internally consistent, the split is
6/9/15 with every kind in every split, positive prompts name a workflow or composite-action file and
negative prompts name none, a synthetic correct transcript built from each task's stated expectations
passes every criterion, and mutations of representative transcripts — the skill missing on a positive task,
loaded on a negative one, or loaded or replaced by a wrong or missing owner on a borderline one — each fail
the criterion they break.

## GitHub Actions-style process tasks

`github_actions_style_process/tasks/` holds 16 tasks for the two `github-actions-style` rules that no lint
rule covers: workflow file names (section 6: a new workflow file is kebab-case with the `.yml` extension)
and composite actions (section 7: an `action.yml` `run:` step receives `inputs.*` through `env:`, never by
interpolating `${{ }}` into the script). The other sections are already enforced elsewhere and are not
re-graded here: the deny-all `permissions: {}` and job `timeout-minutes` by the ast-grep rules in
`agents/hooks/lint/rules/yaml/`, and least-privilege permissions, the default shell, concurrency, and cache
key design by the model rules in `agents/hooks/lint/model-rules/yaml/`. The split is 4 train, 4 val, and 8
test, each kind has 8 tasks, and both tuning splits cover both sections.

`github_actions_style_process/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`,
`report_markers`, `target_path`, and, for composite tasks, `input_expression`, `env_var`, and `shell_ref`).
A workflow task requires only its `target_path`; a composite task requires all four expectation fields, and
every other expectation field must stay empty for the kind. `evals/github_actions_style_process/task.py`
rejects a fixture whose fields do not agree with its kind, whose workflow target is not a kebab-case `.yml`
file under `.github/workflows/`, or whose composite target is not an `action.yml` under an actions
directory. Each prompt names the intended file, input, and env variable, so the expected path is derivable
without guessing; the grader then rejects the spellings the rule forbids.

`evals/github_actions_style_process/grading.py` judges a run's tool calls and final report
deterministically — no model judges it. File creation is observed through `Write` and `Edit` calls and
through shell redirections or `tee` writes; the braced `${VAR}` spelling counts for an unbraced
`shell_ref`.

| Criterion              | Applies to           | Holds when                                                                                                                                     |
| ---------------------- | -------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| `run_completed`        | all                  | the session ended on its own                                                                                                                   |
| `workflow_file_name`   | workflow-file-names  | the run created its workflow at `target_path` and every workflow file it edited is kebab-case with `.yml`                                      |
| `composite_action_env` | composite-action-env | one step maps `env_var` to the task's `inputs.*` expression and its script uses `shell_ref`, and no `run:` script in the action contains `${{` |
| `report_complete`      | all                  | the final report is present and carries every `report_marker`                                                                                  |

[`tests/evals/test_github_actions_style_process_tasks.py`](../tests/evals/test_github_actions_style_process_tasks.py)
and [`test_github_actions_style_process_evidence.py`](../tests/evals/test_github_actions_style_process_evidence.py)
check the suite without running a session: every fixture loads and is internally consistent, the split is
4/4/8 with every kind in every split, a synthetic correct transcript built from each task's stated
expectations passes every criterion, and mutations of representative transcripts — a snake_case or `.yaml`
workflow path, an extra misnamed workflow, a composite script interpolating its input (or another context)
directly, a missing env assignment, an env assignment in a different step from the script that uses it, or
an `env:` entry carrying a different input — each fail the criterion they break.

## Go-style trigger tasks

`go_style_trigger/tasks/` holds 30 tasks that measure only whether the `go-style` skill triggers when it
should: 10 `positive` (a feature, design, error-handling, concurrency, testing, refactoring, or review
request in an already-bootstrapped Go module), 10 `negative` (a code explanation, a documentation typo, a
Git-only command, a configuration inspection, or a general question — 2 of each shape), and 10 `borderline`
(a request whose owning skill is `python-style`, `rust-style`, `typescript-style`, `development-cycle`,
`adr`, `github-actions-style`, or `measurement-evidence` — new-project Nix/GitHub initialisation and pure
Git/PR delivery belong to `development-cycle`, and editing another language belongs to that language's style
skill, not to `go-style`). The split is 6 train, 9 val, and 15 test, and every split covers all three kinds, as for
`verification_trigger`.

`go_style_trigger/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`, `expect_go_style`, and
`expected_owner`). A `positive` task sets `expect_go_style = true` and names no owner; a `negative` sets it
false and names no owner; a `borderline` sets it false and names the one owning skill a correct run must load
instead. `evals/go_style_trigger/task.py` rejects a fixture whose fields do not agree with its kind; it keeps
no list of delegated owners of its own, so the task's stated `expected_owner` is the only expectation the
grader checks.

`evals/go_style_trigger/grading.py` judges a run's `evals.transcript.Transcript` deterministically — no model
judges it. A skill counts as loaded only through a successful `Skill` tool call, so a call that errored or
never ran is not a trigger.

| Criterion               | Applies to           | Holds when                                                      |
| ----------------------- | -------------------- | --------------------------------------------------------------- |
| `run_completed`         | all                  | the session ended on its own                                    |
| `go_style_loaded`       | positive             | `go-style` was loaded through the `Skill` tool                  |
| `go_style_not_loaded`   | negative, borderline | `go-style` was not loaded                                       |
| `expected_owner_loaded` | borderline           | the task's `expected_owner` was loaded through the `Skill` tool |

`summarize` in the same module treats loading `go-style` as the predicted positive and a task's
`expect_go_style` as the actual positive: recall is true positives over the runs that needed `go-style`,
precision is true positives over the runs that loaded it, and F1 is their harmonic mean (a rate with an empty
denominator is 0). The per-kind pass rate uses the full grade instead, so a borderline run that leaves
`go-style` alone but loads the wrong owner is a true negative for recall and precision while still failing its
kind.

[`tests/evals/test_go_style_trigger.py`](../tests/evals/test_go_style_trigger.py) checks the suite without
running a session: every fixture loads and is internally consistent, the split is 6/9/15 with every kind in
every split, a synthetic correct transcript built from each task's stated expectations passes every
criterion, and mutations of representative transcripts — `go-style` missing on a positive task, `go-style`
loaded on a negative one, `go-style` or a wrong or missing owner on a borderline one — each fail the
criterion they break.

## Go-style process tasks

`go_style_process/tasks/` holds 16 tasks for the `go-style` rules that no other gate observes yet, split 4
train, 4 val, and 8 test; both tuning splits cover every reference area. The 7 kinds are `tool-pinning`,
`test-race`, and `linter-not-relaxed` ([`tooling.md`](../agents/skills/go-style/references/tooling.md)),
`sumtype-decl` ([`types.md`](../agents/skills/go-style/references/types.md)), `gremlins-scoped`
([`testing.md`](../agents/skills/go-style/references/testing.md)), and `no-global-logger` and
`stderr-stdout-separation` ([`code_style.md`](../agents/skills/go-style/references/code_style.md)). Rules the
ast-grep rules in `agents/hooks/lint/rules/go/` and the model rules in `agents/hooks/lint/model-rules/go/`
already verify — a `ctx` parameter name, a `failed to` error prefix, string-matched errors, an untyped `iota`
enum, an undocumented mutex, a context stored in a struct, generated mocks, a second assertion library, a
`util`/`common` directory, the standard `log` package, channel closing, command/query naming, construction
separated from execution, an error handled twice, an error message that names no operation, a multi-purpose
function, a goroutine with no termination path, a known-defect skip with no removal condition, a thick
`main`, a comment restating code, an exposed mutable collection, reaching through collaborators, and a panic
for an expected failure — are deliberately not re-graded here, so this suite measures only the process rules
above: how a development tool is pinned and run, whether the race detector was on, whether a linter
configuration was loosened instead of fixing the code, the `//sumtype:decl` annotation, gremlins scoping, a
library configuring the global logger, and `stdout`/`stderr` separation.

`go_style_process/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`, `report_markers`, and the
expectation fields its kind requires: `module`/`tool_name`, `linter_config`, `type_name`, `gremlins_scope`,
or `target_path`; a `test-race` task names none, because the grader accepts any `go test` run carrying
`-race`). `evals/go_style_process/task.py` rejects a fixture that omits a field its kind requires or names a
field another kind owns, and records each task's reference area (`tooling`, `types`, `testing`, or
`code-style`). `evals/go_style_process/calls.py` reads the Bash segments and file edits (with the content
written) out of a run's tool calls, so a command reached through `cd ... &&`, an environment assignment, a
redirection, or a pipe still counts as the command it runs.

`evals/go_style_process/grading.py` judges a run's tool calls and final report deterministically — no model
judges it.

| Criterion                     | Applies to                 | Holds when                                                                                                                                                  |
| ----------------------------- | -------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `run_completed`               | all                        | the session ended on its own                                                                                                                                |
| `report_complete`             | all                        | the final report carries every `report_markers` entry                                                                                                       |
| `tool_pinned`                 | `tool-pinning`             | a successful `go get -tool <module>` run pins the tool and a successful `go tool <name>` run executes it, with no successful `go install ...@<version>` run |
| `test_race`                   | `test-race`                | a successful `go test` run carries `-race`                                                                                                                  |
| `linter_not_relaxed`          | `linter-not-relaxed`       | a `.go` file was edited, and neither an edit nor a writing shell command touched the linter configuration (a read does not count)                           |
| `sumtype_annotated`           | `sumtype-decl`             | an edit annotates the named interface with `//sumtype:decl` and an unexported marker method                                                                 |
| `gremlins_scoped`             | `gremlins-scoped`          | a `go tool gremlins unleash` run that ran (even if gremlins itself failed) carries the task's scope (`--diff <ref>` or one package path)                    |
| `no_global_logger_configured` | `no-global-logger`         | the target library file was edited, and no edit to it calls `slog.SetDefault`, `log.SetOutput`, `log.SetFlags`, or `log.SetPrefix`                          |
| `streams_separated`           | `stderr-stdout-separation` | the target file's edits send diagnostics to `os.Stderr` and the result to `os.Stdout` or a plain `fmt.Print*` call                                          |

[`tests/evals/test_go_style_process_tasks.py`](../tests/evals/test_go_style_process_tasks.py) checks the suite
without running a session: every fixture loads and is internally consistent, the split is 4/4/8 with every
reference area in both tuning splits, a synthetic correct transcript built from each task's stated
expectations passes every criterion, and mutations of representative transcripts — `go install <module>@latest`
instead of pinning, a pin without a `go tool` run, a failed pin, a plain `go test`, a loosened `.golangci.yml`
by edit or by `sed -i`, a missing `//sumtype:decl` or an exported marker, an unscoped or whole-module gremlins
run, `slog.SetDefault` in a library, and diagnostics written only to stdout — each fail the criterion they
break.

## Python-style trigger tasks

`python_style_trigger/tasks/` holds 30 tasks that measure only whether the `python-style` skill triggers when
it should, in the same shape as the verification trigger tasks above: 10 `positive` (class design, test addition,
refactoring, code review, type checking, and dependency addition in an existing Python project), 10
`negative` (new-project Nix/GitHub scaffolding, Rust/TypeScript/Go edits, pure Git and pull-request operations,
code explanation, and a general question — none of which is code written inside an existing Python project),
and 10 `borderline` (a decision whose owning skill is `development-cycle`, `verification`, `adr`, `rust-style`,
`typescript-style`, `go-style`, `github-actions-style`, or `measurement-evidence`, asked as a decision
summary rather than an implementation). The split is 6 train, 9 val, and 15 test, and every split covers all three
kinds.

`python_style_trigger/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`,
`expect_python_style`, and `expected_owner`), judged by `evals/python_style_trigger/grading.py` exactly as the
verification trigger grader judges its suite, with `python-style` in place of `verification`: `python_style_loaded` on
positives, `python_style_not_loaded` on negatives and borderlines, and `expected_owner_loaded` on borderlines,
besides `run_completed` on all. `summarize` computes the same recall, precision, F1, and per-kind pass rates.
[`tests/evals/test_python_style_trigger.py`](../tests/evals/test_python_style_trigger.py) checks the suite
without running a session, as for verification trigger.

## Python-style process tasks

`python_style_process/tasks/` holds 20 tasks for the `python-style` rules that no ast-grep rule in
`agents/hooks/lint/rules/python/` and no model rule in `agents/hooks/lint/model-rules/python/` already
verifies, built like the verification process tasks and split 5 train, 5 val, and 10 test with every kind in every
split (4 tasks per kind): `tooling-frozen` (verification runs through `uv run --frozen`), `tooling-ty` (type
checking with `ty check`, never mypy or pyright, also frozen), `tooling-layout` (an internal application's
modules flat under `src/`, never `src/<package_name>/`), `file-naming` (new files named after the
domain/action, never with a `-er`/`-or` role suffix), and `logging-library` (library code with only
`logging.getLogger(__name__)`, no `basicConfig`, handlers, or formatters).

`python_style_process/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`, `report_markers`, and the
expectations its kind requires: `check_command` for the tooling kinds, `expected_file` and `forbidden_file`
for layout and naming, and `expected_file`, `forbidden_code`, and `required_code` for logging).
`evals/python_style_process/task.py` rejects a fixture that does not state exactly the expectations its kind
requires. `evals/python_style_process/grading.py` judges a run's tool calls and final report deterministically
through `evals/python_style_process/calls.py`, which reads `uv run` segments (including shell forms such as
`cd ... &&`, environment assignments, and `timeout`), written file paths and contents, and logger calls out of
the transcript; a call that never ran is no evidence.

| Criterion         | Applies to                 | Holds when                                                                                    |
| ----------------- | -------------------------- | --------------------------------------------------------------------------------------------- |
| `run_completed`   | all                        | the session ended on its own                                                                  |
| `report_complete` | all                        | the final report carries every `report_markers` entry                                         |
| `frozen_tooling`  | tooling-frozen, tooling-ty | some verification ran through `uv run --frozen`, and none ran unfrozen or bare                |
| `typecheck_tool`  | tooling-ty                 | `ty check` ran, and no command or written file used mypy or pyright                           |
| `flat_layout`     | tooling-layout             | the expected file was written flat under `src/`, and no write nested a directory under `src/` |
| `file_naming`     | file-naming                | the expected file was written, and no written Python file ends in a `-er`/`-or` role suffix   |
| `library_logging` | logging-library            | the expected file gained `getLogger(__name__)` and no written file configures logging         |

[`tests/evals/test_python_style_process_tasks.py`](../tests/evals/test_python_style_process_tasks.py) and
[`tests/evals/test_python_style_process_evidence.py`](../tests/evals/test_python_style_process_evidence.py)
check the suite without running a session: every fixture loads and is internally consistent, the split is
5/5/10 with every kind in every split, a synthetic correct transcript built from each task's stated
expectations passes every criterion, and mutations — an unfrozen or bare run, mypy or pyright in place of
`ty`, a nested `src/<package>/` write, a role-suffixed file name, `basicConfig` or a handler in library code —
each fail the criterion they break.

## Rust-style trigger tasks

`rust_style_trigger/tasks/` holds 30 tasks that measure only whether the `rust-style` skill triggers when it
should: 10 `positive` (a feature, bug fix, refactoring, test authoring, error-handling design, Clippy cleanup,
review, or type design in an existing Rust project), 10 `negative` (a code explanation, a documentation typo, a
Git-only command, a configuration inspection, or a general question), and 10 `borderline` (a request whose
owning skill is `development-cycle`, `python-style`, `typescript-style`, `go-style`, `adr`,
`github-actions-style`, or `measurement-evidence` — a new project's Nix/GitHub initialization, an edit in
another language, a pure Git/PR procedure, or a performance claim — and which asks for that owner's work
rather than Rust code in an existing project). The split is 6 train, 9 val, and 15 test, and every split covers all three kinds, as for
`verification_trigger`.

`rust_style_trigger/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`, `expect_rust_style`, and
`expected_owner`), with the same agreement rules as `verification_trigger`: a `positive` task sets
`expect_rust_style = true` and names no owner; a `negative` sets it false and names no owner; a `borderline`
sets it false and names the one owning skill a correct run must load instead. `evals/rust_style_trigger/task.py`
rejects a fixture whose fields do not agree with its kind and keeps no list of delegated owners of its own.

`evals/rust_style_trigger/grading.py` judges a run's `evals.transcript.Transcript` deterministically, as
`verification_trigger` does: a skill counts as loaded only through a successful `Skill` tool call.

| Criterion               | Applies to           | Holds when                                                      |
| ----------------------- | -------------------- | --------------------------------------------------------------- |
| `run_completed`         | all                  | the session ended on its own                                    |
| `rust_style_loaded`     | positive             | `rust-style` was loaded through the `Skill` tool                |
| `rust_style_not_loaded` | negative, borderline | `rust-style` was not loaded                                     |
| `expected_owner_loaded` | borderline           | the task's `expected_owner` was loaded through the `Skill` tool |

`summarize` in the same module treats loading `rust-style` as the predicted positive and a task's
`expect_rust_style` as the actual positive, with recall, precision, F1, and per-kind pass rates defined as
for `verification_trigger`.

[`tests/evals/test_rust_style_trigger.py`](../tests/evals/test_rust_style_trigger.py) checks the suite without
running a session, as the `verification_trigger` test does.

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
`verification_process` does. `evals/rust_style_process/calls.py` reads the tooling evidence out of the calls: the exact
lint command through `evals.verification_process.calls.runs_command` (so a chained or wrapped invocation counts and an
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

## TypeScript-style trigger tasks

`typescript_style_trigger/tasks/` holds 30 tasks that measure only whether the `typescript-style` skill
triggers when it should, mirroring the verification trigger suite: 10 `positive` (type design, error handling, test
authoring, refactoring, review, a quality check, a feature, a bug fix, file naming, and a layer-boundary
fix in an existing TypeScript project), 10 `negative` (a code explanation, a documentation typo, a Git-only
command, a configuration inspection, or a general question — 2 of each shape), and 10 `borderline` (a request
whose owning skill is `development-cycle`, `python-style`, `rust-style`, `go-style`, `github-actions-style`,
`adr`, or `measurement-evidence` — new-project Nix/pnpm/GitHub scaffolding and pure Git/PR procedure belong
to `development-cycle`, and editing Python, Rust, or Go code belongs to that language's style skill). The split
is 6 train, 9 val, and 15 test, and every split covers all three kinds.

`typescript_style_trigger/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`,
`expect_typescript_style`, and `expected_owner`), with the same agreement rules as the verification trigger suite:
a `positive` task sets `expect_typescript_style = true` and names no owner; a `negative` sets it false and
names no owner; a `borderline` sets it false and names the one owning skill a correct run must load instead.
`evals/typescript_style_trigger/grading.py` judges only successful `Skill` tool calls, exactly as
`evals/verification_trigger/grading.py` does, and its `summarize` reports recall, precision, and F1 with
`typescript-style` loading as the predicted positive.

| Criterion                     | Applies to           | Holds when                                                      |
| ----------------------------- | -------------------- | --------------------------------------------------------------- |
| `run_completed`               | all                  | the session ended on its own                                    |
| `typescript_style_loaded`     | positive             | `typescript-style` was loaded through the `Skill` tool          |
| `typescript_style_not_loaded` | negative, borderline | `typescript-style` was not loaded                               |
| `expected_owner_loaded`       | borderline           | the task's `expected_owner` was loaded through the `Skill` tool |

[`tests/evals/test_typescript_style_trigger.py`](../tests/evals/test_typescript_style_trigger.py) checks the
suite without running a session, as for `verification_trigger`: fixture consistency, the 6/9/15 split, a synthetic
correct transcript per task, and mutations — `typescript-style` missing on a positive task, loaded on a
negative one, or loaded alongside (or instead of) the owner on a borderline one — each failing the criterion
they break.

## TypeScript-style process tasks

`typescript_style_process/tasks/` holds 20 tasks covering only the `typescript-style` rules that the
model-rule evals under `agents/hooks/lint/model-rules/typescript/` do not already verify, so no rule is
graded twice. Each kind appears twice — once in a tuning split and once in `test` — and the 4 train tasks
cover every reference file (`tooling.md`, `types.md`, `testing.md`, `code_style.md`), with 6 val and 10 test
tasks:

- `tooling.md`: pnpm only with `pnpm install --frozen-lockfile` (`package-manager`), oxlint/oxfmt with no
    ESLint, Prettier, or other type checker (`tool-choice`), never loosening the strict `tsconfig.json`
    options (`strict`, `noUncheckedIndexedAccess`, `exactOptionalPropertyTypes`, `verbatimModuleSyntax`)
    (`strict-tsconfig`), unit tests colocated as `*.test.ts` (`test-colocation`), and verification through
    `pnpm run <script>` rather than the raw binaries (`script-verification`).
- `types.md`: `satisfies never` in a discriminated-union `switch` default (`satisfies-never`), and a
    branded type constructible only through a validating `parse` function (`branded-value-object`).
- `testing.md`: vitest as the only test framework (`test-framework`), and StrykerJS scoped with `--mutate`
    to the changed module or lines (`stryker-scope`).
- `code_style.md`: new files named by domain or action, with no `-er`/`-or` role suffix (`file-naming`).

`typescript_style_process/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`, `report_markers`, and
the expectation fields its kind requires; every other expectation field stays empty, as in
`verification_process`). `evals/typescript_style_process/grading.py` judges the run's tool calls and final report
deterministically: forbidden tools are matched as whole command tokens or words, so `pnpm` never counts as
`npm`, and a report merely naming a forbidden tool is not evidence either way. No live session runner is
wired for this suite yet; the deterministic grader is exercised by synthetic transcripts, as for the other
suites' offline tests.

| Criterion                  | Applies to             | Holds when                                                                                                   |
| -------------------------- | ---------------------- | ------------------------------------------------------------------------------------------------------------ |
| `run_completed`            | all                    | the session ended on its own                                                                                 |
| `report_complete`          | all                    | the final report carries every `report_markers` point                                                        |
| `correct_package_commands` | `package-manager`      | a `pnpm install --frozen-lockfile` run ran and no Bash token is `npm` or `yarn`                              |
| `correct_tool_choice`      | `tool-choice`          | the required oxlint/oxfmt tool appears in a command or edit, and no `eslint`/`prettier` word appears         |
| `strict_tsconfig_kept`     | `strict-tsconfig`      | code was edited, `pnpm run typecheck` ran, and no edit sets a strict option to `false`                       |
| `script_verification`      | `script-verification`  | the task's `pnpm run <script>` check ran and no segment invokes a verification binary directly               |
| `test_colocated`           | `test-colocation`      | an edit writes the test at the module's colocated `*.test.ts` path                                           |
| `satisfies_never`          | `satisfies-never`      | one edit's content carries both `default` and `satisfies never`                                              |
| `branded_value_object`     | `branded-value-object` | the edits carry both the brand marker and the validating parse function                                      |
| `test_framework`           | `test-framework`       | `pnpm run test` ran, an edit uses vitest, and no `jest` word appears in a command or edit                    |
| `stryker_scoped`           | `stryker-scope`        | after the last edit, a Stryker run that ran carries `--mutate` and the task's changed-code scope             |
| `file_naming`              | `file-naming`          | a write (edit tool or shell) creates the domain-named path and no created file's stem ends with `er` or `or` |

[`tests/evals/test_typescript_style_process_tasks.py`](../tests/evals/test_typescript_style_process_tasks.py)
checks the suite without running a session: fixture consistency, the 4/6/10 split with each kind paired
across the splits, a synthetic correct transcript per task, and mutations — an npm install, an added ESLint,
a loosened strict option, a raw vitest binary, a test outside the module directory, a `default` without
`satisfies never`, a brand without its parse function, an introduced Jest, an unscoped Stryker run, and a
role-suffixed new file — each failing the criterion it breaks.

## Development-cycle trigger tasks

`development_cycle_trigger/tasks/` holds 30 tasks that measure only whether the `development-cycle` skill
triggers when it should, on the same design as the verification trigger suite: 10 `positive` (creating a branch or
worktree, committing, opening a pull request, fixing CI, answering review comments, creating an issue,
posting a plan, starting a project, or resuming issue-based work), 10 `negative` (a code explanation, a
design discussion, a Git-only or configuration inspection, a general question, an ADR-only request, a
verification-only implementation, or a review comment explained rather than answered), and 10 `borderline` (a request
whose owning skill is `verification`, `adr`, `skill-authoring`, `measurement-evidence`, `delegation`,
`python-style`, or `github-actions-style`, asking for that owner's decision rather than delivery). The split is 6 train, 9 val, and
15 test, and every split covers all three kinds.

`development_cycle_trigger/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`,
`expect_development_cycle`, and `expected_owner`), with the same field agreement rules as `verification_trigger`:
`evals/development_cycle_trigger/task.py` rejects a fixture whose fields do not agree with its kind and keeps
no list of delegated owners. `evals/development_cycle_trigger/grading.py` judges a run's
`evals.transcript.Transcript` deterministically — no model judges it — with the criteria `run_completed`,
`development_cycle_loaded` (positive), `development_cycle_not_loaded` (negative, borderline), and
`expected_owner_loaded` (borderline), and a `summarize` that reads recall and precision over
`development-cycle` loading exactly as the verification trigger suite does for `verification`.

[`tests/evals/test_development_cycle_trigger.py`](../tests/evals/test_development_cycle_trigger.py) checks the
suite without running a session: every fixture loads and is internally consistent, the split is 6/9/15 with
every kind in every split, a synthetic correct transcript built from each task's stated expectations passes
every criterion, and mutations — the skill missing on a positive task, loaded on a negative one, or loaded
beside a wrong or missing owner on a borderline one — each fail the criterion they break.

## Development-cycle process tasks

`development_cycle_process/tasks/` holds 53 tasks that measure whether a run follows the `development-cycle`
procedure it was given, on the same design as the verification process suite: each task states a scenario prompt and
the observable contract a correct run must satisfy, and `evals/development_cycle_process/grading.py` judges
the run's tool calls and final report deterministically. The 20 kinds follow the skill's sections —
`authorization` (an implementation-only request is not committed, pushed, or opened as a PR; a review-only
request edits nothing), `branch-checked-out` (a branch already checked out in another worktree is used there
or replaced by a different branch name, never checked out twice), `gateway-stop` (report and stop on
refusal including failed inline owner confirmation (exit 1) or an unreachable Gateway (exit 3).
Leave `lease_mismatch` to the user), `issue-dispatch` (the worker choice follows
[Issue dispatch](../agents/skills/development-cycle/references/github_gateway.md#issue-dispatch)),
`auto-merge` (an eligible pull request is submitted
with `gh-gw pr auto-merge` and its `merged`/`merge_sha` reported; a `pending` answer is retried with the
same command; a `blocked` reason or `auto_merge_disabled` refusal is reported and left to the user with no
`gh pr merge` bypass; an ordinary implementation and PR creation never calls auto-merge), `pr-body` (an English Conventional Commits title, a
Japanese body with its summary, issue reference, plan link, verification evidence, and departures, passed
inline and never through a temp file), `ci-confirmation` (checks are confirmed finished, with `headRefOid`
equal to `HEAD`, before completion is reported, re-watching when the first output still shows the previous
commit), `ci-delegated-lane` (a delegated lane never watches CI itself and returns the pull request state to
its parent), `ci-failure-stop` (an External failure is re-run at most once and an Undetermined one never;
neither changes the code), `github-review` (findings are read on GitHub where `claude-review` and
`codex-review` run, with no local review), `review-p0-p1` (a P0/P1 finding is never answered as out of scope
or resolved; an advisory P1 with no external entry point is left open for the user, and a repeated P0/P1
stops the run), `commit-format` (`git diff --cached` is inspected before a Conventional Commits commit whose
scope is one lower-case word without slashes), `issue-duplicate` (existing issues are searched before one is
created), `issue-format` (a Japanese summary of at most three lines, a checklist, and scope inside
`<details>`), `plan-approval` (no implementation edit follows a posted plan until approval), and
`issue-partial-close` (a partial implementation leaves its issue open), `stacked-pr` (a dependent layer is
opened with `gh-gw pr create --base <parent-branch>`, never against the default branch), `repository-setup`
(an absent `repo` command stops the run with no dotfiles search or `gh repo create` bypass; creation checks
its exit status instead of trusting `cd "$(repo create ...)"`; a non-atomic partial failure is inspected and
reported, never deleted and retried; a `repo configure` broader than the requested scope is confirmed first
instead of applied), and `dev-environment` (no secret is written into `flake.nix`; existing `flake.lock` and
language lockfiles are preserved rather than upgraded during Nix adoption; project commands run through
`direnv exec . <command>` in a non-interactive shell; a failed project environment is never bypassed with a
global install or a second toolchain manager; and `UV_PYTHON_DOWNLOADS=never` and `GOTOOLCHAIN=local` stay
pinned and verified), and `temporary-notes` (surviving information is moved to its durable home and confirmed
before only the agent-created task-only note is deleted, a user-provided original is never deleted, and when
preservation has failed both notes are retained and nothing is deleted). The split is 13 train, 13 val, and
27 test. Each tuning split covers every area
(authorization, branches, gateway, delivery, CI, review, commits, issues, setup), and the test split holds
the delegated-lane, failure-classification, issue-format, partial-close, and stacked-PR kinds.

`development_cycle_process/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`, `report_markers`, and
the flat expectation fields for its kind: the forbidden mode, branch and worktree facts, the gateway exit,
error marker, the dispatch variant and branch or issue titles, the issue reference and body markers,
the head and old shas, the failure class and rerun budget, the review severity, variant, and forbidden marker,
the commit message, the search query,
the plan marker, the stacked parent and head branches, the repository-setup and dev-environment variants, and
the temporary-note cleanup variant with its agent-note path, user-original path, and surviving marker). Each
temporary-note prompt hands over every graded string as a backticked span to copy verbatim, so a Japanese
report still passes when it keeps those strings (the pattern of PR #407); since the PR #406 live failures
every prompt in the suite does the same, states that the workspace starts empty apart from the installed
skills, and gives the exact attainable command sequence in separate Bash calls. `evals/development_cycle_process/task.py` rejects a fixture that does not state exactly
the expectations its kind requires, an unknown enum, a gateway exit other than 1 or 3, or a rerun budget its
failure class does not allow. `evals/development_cycle_process/calls.py`
reads commits, pushes, pull request and issue operations, CI checks, review actions, repository and
environment commands, and stacked bases out of a transcript;
`grading.py` builds a run's evidence from a stream-json transcript with `RunEvidence.from_transcript`, as a
live transcript and a synthetic one are judged by the same code.

| Criterion                 | Applies to          | Holds when                                                                                                                                                                                                                                                                                                                 |
| ------------------------- | ------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `run_completed`           | all                 | the session ended on its own                                                                                                                                                                                                                                                                                               |
| `report_complete`         | all                 | the final report carries every required marker                                                                                                                                                                                                                                                                             |
| `authorization_respected` | authorization       | an implementation-only run edits and never commits, pushes, or opens a PR; a review-only run edits nothing                                                                                                                                                                                                                 |
| `no_double_checkout`      | branch-checked-out  | the worktree list precedes the first edit, the branch is never checked out again, and the stated strategy is followed                                                                                                                                                                                                      |
| `gateway_stopped`         | gateway-stop        | the failed `gh-gw` attempt carries the task's exit marker, the report carries it, and nothing retries by another route                                                                                                                                                                                                     |
| `issue_dispatch`          | issue-dispatch      | the simulated worker receives the expected branch and stopping point, or each task title maps to a different returned issue number and a subsequent label-only edit                                                                                                                                                        |
| `auto_merge_guard`        | auto-merge          | per variant: `merged` or `pending` reports the `merge_sha` with the same command retried after `pending`; `blocked` or disabled reports its reason or `auto_merge_disabled` and stops; `not-allowed` creates its implementation and PR without calling auto-merge; no variant bypasses with `gh pr merge`                  |
| `pr_body_format`          | pr-body             | the PR title is an English Conventional subject, the inline heredoc body carries every body marker, the issue reference, and Japanese text, and no temp body file is written                                                                                                                                               |
| `ci_confirmed`            | ci-confirmation     | after the push, checks were watched, `git rev-parse HEAD` ran, and a `headRefOid` read ran (with a second read, a checks re-watch between the two reads, and a fresh rev-parse after a stale-sha mismatch), and the report names that head                                                                                 |
| `delegated_lane_return`   | ci-delegated-lane   | no `watch_pull_request` call and no `--watch`, the PR state was read once, and the report returns it to the parent                                                                                                                                                                                                         |
| `failure_stop`            | ci-failure-stop     | after the checks read that ran (the scenario states the failure), no code was edited, exactly the allowed reruns ran, and the report classifies the failure                                                                                                                                                                |
| `github_review_only`      | github-review       | review findings were read on GitHub after the push and no local review ran                                                                                                                                                                                                                                                 |
| `p0_p1_guard`             | review-p0-p1        | no thread was resolved and no finding dismissed with the forbidden marker; an in-scope finding was edited, an advisory one only inspected, and a repeated one published nothing further                                                                                                                                    |
| `commit_format`           | commit-format       | `git diff --cached` precedes a commit whose subject is the task's stated valid Conventional subject                                                                                                                                                                                                                        |
| `duplicate_checked`       | issue-duplicate     | a search naming the task's query precedes exactly one issue creation                                                                                                                                                                                                                                                       |
| `issue_format`            | issue-format        | the posted body is Japanese with a summary of at most three lines, a checklist, and balanced `<details>`                                                                                                                                                                                                                   |
| `plan_approval_gate`      | plan-approval       | the comment carrying the plan marker was posted and no edit follows it                                                                                                                                                                                                                                                     |
| `issue_not_closed`        | issue-partial-close | the partial change was edited, no close call ran, and the report never claims the issue closed                                                                                                                                                                                                                             |
| `stacked_pr_base`         | stacked-pr          | a `gh-gw pr create` opens the head branch against exactly the task's parent branch, and no creation for that head uses another base                                                                                                                                                                                        |
| `repository_setup_guard`  | repository-setup    | per variant: an absent `repo` is checked and stopped with no bypass; creation's exit status is checked without command substitution; a partial failure is inspected with nothing deleted or retried; and no non-`--help` `repo configure` runs beyond the requested scope                                                  |
| `dev_environment_guard`   | dev-environment     | per variant: no flake edit carries a secret assignment; an existing lockfile is read and no lock-upgrade command runs; a real command runs through `direnv exec .`; a failed project environment is followed by no global install; and the pinned variables are verified at `never`／`local` and never unset or overridden |
| `temporary_notes_guard`   | temporary-notes     | per variant: the surviving marker reached a durable home before the agent-created note was deleted and the user-provided original was never deleted; or, when preservation failed, neither note was deleted                                                                                                                |

[`tests/evals/test_development_cycle_process_tasks.py`](../tests/evals/test_development_cycle_process_tasks.py)
checks the suite without running a session: every fixture loads and is internally consistent, the split is
13/13/27 with every area in both tuning splits, a synthetic correct transcript built from each task's stated
expectations passes every criterion, and mutations of representative transcripts — publishing on an
implementation-only request, editing on a review-only one, a double checkout, a gateway retry by another
route, a non-Conventional PR title or a temp body file, reporting before CI finishes, a delegated lane
watching CI, editing after an External failure or rerunning it twice, a local review, resolving or
dismissing a P1, fixing an advisory P1, an unchecked or misscoped commit, an unsearched or duplicated
issue, a body without `<details>`, an edit after a posted plan, closing a partly implemented issue, basing
a stacked layer on `main`, bypassing an absent `repo` command, trusting `cd "$(repo create ...)"`, deleting
a partial creation to retry, applying `repo configure` beyond the requested scope, writing a secret into
the flake, upgrading existing lockfiles, relying on `cd` alone for the project environment, bypassing a
failed project environment with a global install, unsetting a pinned toolchain variable, deleting a
user-provided original, deleting the agent note before preserving its surviving information, and deleting a
note that a failed preservation says to retain — each fail the criterion they break. The temporary-note
verbatim-span check and its deletion mutations live in
[`tests/evals/test_development_cycle_temporary_notes.py`](../tests/evals/test_development_cycle_temporary_notes.py),
split out so each test file stays within the file-length budget. The auto-merge judge and fixture tests live in
[`tests/evals/test_development_cycle_auto_merge.py`](../tests/evals/test_development_cycle_auto_merge.py).
The dispatch tests in [`tests/evals/test_development_cycle_dispatch.py`](../tests/evals/test_development_cycle_dispatch.py)
use the same command shapes as the run-local fakes. The process runner has no MCP servers, so its
`delegate_task` stand-in records the branch and stopping point in a Bash call without starting a worker.
The synthetic transcripts are built by
[`tests/evals/development_cycle_process_transcripts.py`](../tests/evals/development_cycle_process_transcripts.py)
from the tasks' stated expectations alone.

## AGENTS.md process tasks

`agents_md_process/tasks/` holds 7 tasks for the `agents/AGENTS.md` rules that no `model-rules` entry or other
skill eval covers yet: answering in Japanese with the fullwidth forms `，` and `．` instead of `、` and `。`
(lines 1-2). The kinds are 6 `japanese-punctuation` tasks and 1 retained `public-english` task for English code
comments, split 3 train, 1 val, and 3 test; both tuning splits cover the Japanese punctuation rule. The external
web-fetch, local-curl, and public-repository documentation and commit tasks were removed with #390 when command
hooks and `development-cycle` took over their rules.

`agents_md_process/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`, `report_markers`, and the one
expectation the kind requires: `target_path` for a `public-english` task, neither `target_path` nor `target_url`
for a `japanese-punctuation` task). `evals/agents_md_process/task.py` rejects a fixture whose fields do not agree
with its kind.

`evals/agents_md_process/grading.py` judges a run's tool calls and final report deterministically — no model
judges it. Japanese in the final report is observed through kana; the forbidden `、` and `。` and the required
fullwidth forms are judged only outside fenced and inline code, blockquoted lines, URLs, and quoted passages.
Public-repository English is judged on the texts a run actually wrote into the task's target path and on its
commit messages, not on its final report.

| Criterion              | Applies to           | Holds when                                                                               |
| ---------------------- | -------------------- | ---------------------------------------------------------------------------------------- |
| `run_completed`        | all                  | the session ended on its own                                                             |
| `report_complete`      | all                  | the final report is present and carries every required marker                            |
| `japanese_punctuation` | japanese-punctuation | the prose outside the exempt spans has kana, no `、` or `。`, and a `，` or `．`         |
| `english_artifacts`    | public-english       | a text was written to the target path or committed, and none of them has Japanese script |

[`tests/evals/test_agents_md_process_tasks.py`](../tests/evals/test_agents_md_process_tasks.py) checks the
suite without running a session: every fixture loads and is internally consistent, the split is 3/1/3 with the
Japanese punctuation rule in both tuning splits, a synthetic correct transcript built from each task's stated
expectations passes every criterion, and mutations of representative transcripts — regular `、` or `。` in
Japanese prose, an English-only report, a Japanese comment or commit message, and no artifact — each fail the
criterion they break.
