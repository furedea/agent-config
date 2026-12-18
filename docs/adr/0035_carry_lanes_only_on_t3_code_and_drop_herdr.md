# Carry lanes only on T3 Code and drop Herdr

## Context and Problem Statement

[Use guarded T3 MCP tools and drop the t3 thread CLI](0045_use_guarded_t3_mcp_tools_and_drop_the_t3_thread_cli.md) makes T3 Code the transport that
hands approved lanes to agent sessions. Lanes first ran in Herdr TUI panes, whose forms the sandbox,
the command guard, and a per-session ownership record had to admit; an alternative transport then ran them in herdr-core
terminals through the Herdr app's `hc` CLI (#280). Herdr TUI panes stayed for an explicit user request, and herdr-core
was dropped when the Herdr app went unused (#299). The user now runs agents only through T3 Code (#306); Herdr TUI stays
in `furedea/dotfiles` for the human's own multi-terminal and `herdr remote` use. Should this repository keep carrying a
lane transport that nobody starts?

## Considered Options

- Carry lanes only on T3 Code, and remove every Herdr rule, guard, ownership record, skill, and cleanup path
- Carry lanes on T3 Code, with Herdr TUI panes still available on an explicit request
- Keep herdr-core terminals as an alternative transport
- Keep Herdr panes as the only transport, as before T3 Code

## Decision Outcome

Chosen option: "Carry lanes only on T3 Code, and remove every Herdr rule, guard, ownership record, skill, and cleanup
path", because an unused transport still costs a sandbox exclusion (`herdr *`), a command grammar and an ownership
record in the guard, a skill, and a worktree cleanup path, and the unsandboxed exclusion is attack surface that buys
nothing.

- The settings exclude no `herdr` command from the sandbox and the command policy has no `herdr` rule, so any `herdr`
    call stays in the sandbox and asks.
- The verification hooks record no Herdr workspace or agent; delegated child threads are bounded by `guard_delegation.py` instead.
- `cleanup_worktrees.py` sweeps only `~/.t3/worktrees` and closes no Herdr workspace.
- When T3 Code is unavailable, the parent starts no lane and reports the reason to the user; there is no other
    transport to switch to.

Keeping Herdr TUI panes on request, the previous decision, was rejected because it is not used, while the
exclusion, the guard, and the cleanup path stay live regardless. herdr-core was rejected for the reason it was dropped:
its only purpose, following lanes in the Herdr app, no longer applies, and its protection rests on a long agent-option
list that must be maintained against `hc` changes. Herdr panes as the only transport were rejected because they leave the lanes in a terminal on one machine, which the T3 Code transport decisions keep.

### Consequences

- Good, because one fewer command family runs outside the sandbox, and the guard, the ownership records, the skills, and
    the cleanup script shrink to the one transport in use.
- Bad, because lanes cannot run when T3 Code is unavailable, and a Herdr or herdr-core transport would need its grants,
    guard, ownership record, and skill written again to return.
