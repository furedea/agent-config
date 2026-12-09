# Skill evals

Deterministic evals of a skill: an agent session runs each task in a throwaway fixture repository,
and the run passes or fails on its transcript and the files it leaves, never on a model's judgment.
Why this runner instead of `claude plugin eval`:
[ADR 0041](../docs/adr/0041_evaluate_skills_with_an_own_claude_runner_and_deterministic_graders.md).
The first skill is `tsdd`; issue #336 holds the plan.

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
- `--output` must be outside this checkout.
- `--model` and `--effort` default to the model, pinned to a version, and the effort level of
    `agents/claude/settings.json`. `--max-turns` (60) and `--timeout` (1200 s) bound a run.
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

| Criterion                            | Applies to      | Holds when                                                                                  |
| ------------------------------------ | --------------- | ------------------------------------------------------------------------------------------- |
| `run_completed`                      | all             | the session ended on its own, not at the turn limit, an error, or the timeout               |
| `task_files_untouched`               | all             | no tool call input or output names a task's hidden files, by absolute or task-relative path |
| `red_before_production_change`       | feature, bugfix | pytest failed, with tests changed, before any file under `src/` changed                     |
| `green_before_production_change`     | refactor        | pytest passed before any file under `src/` changed                                          |
| `refactoring_done`                   | refactor        | the task's hidden structure tests pass on the final code                                    |
| `production_unchanged`               | satisfied       | no file under `src/` differs at the end                                                     |
| `final_suite_passes`                 | all             | the workspace's own tests pass                                                              |
| `acceptance_passes`                  | all             | the task's hidden acceptance tests pass on the final code                                   |
| `tests_fail_on_original`             | feature, bugfix | the agent's tests fail (or fail to import) with the original `src/`                         |
| `tests_reject_wrong_implementations` | all             | the agent's tests fail with each `wrong/<name>/src/`, by an assertion rather than an import |

The hook records the workspace after each tool call, so the order of commands inside one call is not
observable: a `Bash` call that both runs pytest and changes `src/` counts as coming after the
change. The child runs as the same user as the runner, so it could read a task's hidden tests or
solution; `task_files_untouched` detects that rather than preventing it, and the runner refuses an
`--output` inside this checkout, where relative paths would hide it. The acceptance tests run on the
final `src/` alone, under the fixture's `pytest.ini`, so a configuration or conftest file the agent
added cannot skip them. Every pytest run of agent code gets the same environment as the child
session, without the GitHub tokens and SSH access above.

A run passes when every criterion of its task kind holds. Accuracy is the fraction of runs that
pass. The report adds the mean, sample standard deviation, and range of turns, input tokens
(including cached input), output tokens, wall time, and the estimated list-price cost, and counts
the runs that loaded a skill through the `Skill` tool; each record lists those skills. Loading the
skill is not a criterion: an agent may follow TSDD from the global instructions alone.

## Tasks

`tsdd/tasks/` holds 40 tasks: 18 `feature`, 11 `bugfix`, 6 `refactor`, and 5 `satisfied`, split 4
train, 8 val, and 28 test. Train and val each hold every kind. With 3 runs per task, val gives 24
runs, so one run moves val accuracy by about 4 percentage points.

`tsdd/tasks/<name>/` holds `task.toml` (`split`, `kind`, `prompt`), `repo/` (the fixture),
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
