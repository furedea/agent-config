# Budget each feedback layer and report runs over budget

## Context and Problem Statement

As models get faster, the waits that are not the model's own, such as tests, hooks, and CI, decide how long a task
takes. On 2026-12-09 the Stop verification of this repository took 186 to 262 seconds and once hit the 300-second
cut-off, and 68 to 112 seconds of the five-minute CI test job went to rebuilding agent-harness (#332). The layer policy
of May 2026 said only "milliseconds to seconds" for PostToolUse, "seconds" for Stop and pre-commit, and "minutes" for
CI; no number was written down or checked, so a layer could slow down without anyone noticing, and both findings
above were found by chance. Issue #337 asks for a budget per layer, a measurement that keeps running, and a way to
notice a run over budget.

## Considered Options

- A numeric budget per layer; the hooks record each run's duration and whether it was over budget, and a run over
    budget is reported, never a failure
- The same budgets, enforced: CI fails and Stop blocks when a run is over budget
- No numbers: keep the qualitative layer policy
- Where the hook durations are recorded:
    - The audit log, as a `Timed` row
    - The Stop duration in the verification record's `results.json`
    - Nowhere here: read them from the providers' transcripts or atuin threads

## Decision Outcome

Chosen option: "A numeric budget per layer, recorded and reported but never a failure", because a number is what makes
a slowdown visible, while a time limit that fails a check turns a loaded machine or a cold cache into a flaky gate, and
the fix (splitting tests, caching a build) is not something the agent can do at the moment a run is slow.

| Layer                                             | Budget                                           | Measured by                                                                                     |
| ------------------------------------------------- | ------------------------------------------------ | ----------------------------------------------------------------------------------------------- |
| PostToolUse (lint and format of one edit)         | 2 s per checked file                             | `lint_format.py`, as a `Timed` row in the audit log                                             |
| Stop (the tests related to the session's changes) | 60 s; the 300 s per check stays the hard cut-off | `session_gate.py`, as a `Timed` row for each pass that ran a check                              |
| pre-commit                                        | 30 s                                             | the repository's hook manager: lefthook prints each command's time and the total in its summary |
| CI (the longest job)                              | 5 min                                            | the job's `started_at` and `completed_at` in the GitHub Actions API                             |

- The budgets are first estimates from 2026-12-09: PostToolUse runs on every edit; Stop took 186 to 262 s; in
    furedea/dotfiles ls-lint alone took 54 to 112 s at pre-commit; the agent-config test job takes about 5 minutes.
    Revise a number when measurements show it is wrong.
- A hook row records the hook's own work, not interpreter start-up or the provider's overhead. An edit with no
    supported file and a Stop that reused every receipt record nothing, because nothing ran. The model rules that
    follow verification at Stop keep their own budget and record their `seconds` in `results.json`.
- Each row carries its budget and whether the run was over it, so a reader does not copy the numbers. The reader
    contract is in [Design: Verification](../DESIGN.md#verification).
- The hook rows go to the audit log because it is the one record the hooks already append to for every provider,
    bounded by [ADR-0005](0005_bound_external_agent_audit_logs.md) and writable only by the hooks.
- harness-doctor in furedea/dotfiles reads the rows and notifies when a layer goes over budget or comes back under;
    for CI it reads the Actions API weekly. Both are outside this repository.
- Rules that keep feedback fast, such as forbidding I/O in pure tests or heavy module-level imports, are placed in the
    tier order of [ADR-0023](0023_place_skill_responsibilities_at_the_earliest_sufficient_tier.md): static
    analysis, then runtime checks, then model judgement, and skill text only when none of those can decide.

### Consequences

- Good, because every PostToolUse and Stop run leaves a duration with its budget, so a slowdown shows up without
    anyone timing it by hand.
- Good, because a run over budget never blocks work, so a budget can start as an estimate and be corrected.
- Bad, because a report can be ignored; only a notification on a change of state keeps it from becoming noise.
- Bad, because pre-commit and CI are measured outside this repository, so their reports depend on harness-doctor.
- Bad, because the audit log now holds durations as well as refusals, so a reader must filter rows by `event`.

## More Information

Dropped for these reasons:

- Enforcing the budgets: a flaky gate costs more than a slow one, and the hard cut-offs (300 s per check, the
    providers' hook timeouts) already stop a run that hangs.
- No numbers: the 300-second cut-off was hit without any warning before.
- The Stop duration in `results.json`: it keeps only a session's latest pass, and PostToolUse has no session record,
    so a reader would need two formats for two layers.
- Transcripts and atuin: Claude Code's transcript sets `durationMs` on only some hook runs (45 of 334 edits in a
    sample of 60 sessions), the other providers record none, and atuin has only differences of message timestamps
    ([ADR-0029](0029_leave_session_content_to_atuin_and_keep_only_guard_and_approval_records.md)).
