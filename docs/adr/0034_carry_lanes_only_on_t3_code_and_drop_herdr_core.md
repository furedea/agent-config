# Carry lanes only on T3 Code and drop herdr-core

## Context and Problem Statement

ADR-0028 hands approved lanes to T3 Code threads, and an alternative transport ran lanes in herdr-core terminals
through the Herdr app's `hc` CLI, for when the human asked for the Herdr app or T3 Code was unavailable (#280). The
Herdr app is no longer used (#299). Should the repository keep carrying a transport that nobody runs?

## Considered Options

- Carry lanes only on T3 Code, with Herdr TUI panes still available on an explicit request
- Keep herdr-core terminals as the alternative transport
- Remove Herdr TUI panes together with herdr-core

## Decision Outcome

Chosen option: "Carry lanes only on T3 Code, with Herdr TUI panes still available on an explicit request", because
an unused transport still costs a guard, a terminal ownership record, a skill reference, and a sandbox exclusion, and
the sandbox exclusion (`hc *`) and the guard that bounds it are unsandboxed attack surface that buys nothing.

- The parent never starts a lane with `hc`: the guard has no `hc` rules and the settings have no `hc *` exclusion, so
    any `hc` call stays in the sandbox and asks.
- When T3 Code is unavailable, the parent starts no lane and reports the reason to the user, as ADR-0028 decided; it
    does not switch to another transport on its own.
- Herdr TUI panes stay deprecated and are used only on the user's explicit request, with `herdr-delegation`, the
    `herdr *` exclusion, and the `~/.herdr/worktrees` cleanup.

Keeping herdr-core was rejected because its only reason, following lanes in the Herdr app, no longer applies, and its
protection rests on a long agent-option list and an ownership record that must be maintained against `hc` changes.
Removing Herdr TUI panes too was rejected as a separate decision: ADR-0028 keeps them until a later Issue removes them.

### Consequences

- Good, because one fewer command family runs outside the sandbox, and the guard, ownership records, and skill
    references shrink to the T3 Code and Herdr TUI transports.
- Bad, because lanes cannot run when T3 Code is unavailable, and herdr-core would need its guard, ownership record, and
    reference written again to return.

Related: [ADR-0028](0028_hand_approved_lanes_to_t3_code_threads.md).
