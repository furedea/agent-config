# Allow only approved delegation workers

## Context and Problem Statement

T3's delegation tools start a child session on the provider, model, and options the caller names, and inherit the
caller's values for an omitted field. `guard_delegation.py` therefore allowed one recipient only, `pi` with model
`default`, so no agent could pick a model or an effort by itself. The user runs four approved configurations instead —
`pi` with `default`, `codex` on `gpt-6.3-astra` with `reasoningEffort` `xhigh`, `claudeAgent` on `claude-opus-5-5` with
`effort` `high`, and `antigravity` on `gemini-4-neon` with `thought_level` `high` — and wants `codex` as the default
worker. Which combinations may an agent choose, and how does a lane stay on the default instead of drifting between
the approved providers?

## Considered Options

- Allowlist the four approved provider, model, and effort combinations in `guard_delegation.py`, with `codex` as the
    default worker
- Keep the `pi`/`default` recipient and refuse every other provider
- Let the skill prose pick a worker and keep the guard permissive

## Decision Outcome

Chosen option: "Allowlist the four approved combinations and make `codex` the default worker", because the guard is
enforced code while the choice of worker is policy, so the approved set can widen without letting an agent invent a
model or an effort, and one fixed default keeps lanes comparable between sessions.

- `guard_delegation.py` accepts `delegate_task` and `create_threads` from `target.providerInstanceId` or
    `target.driverKind` and `t3_thread_launch` from `modelSelection.instanceId` or `modelSelection.provider`. Every
    named provider field must agree, and an omitted, unknown, or conflicting provider, a missing or wrong model, and a
    missing or wrong effort are refused.
- Effort is read from `options` in both shapes the MCP tools accept: a dict such as `{"reasoningEffort": "xhigh"}` and
    a list such as `[{"id": "reasoningEffort", "value": "xhigh"}]`. The option id is the one its own provider uses
    (`reasoningEffort`, `effort`, or `thought_level`), so a value under another provider's id does not count.
- The Codex model and effort come from `~/.codex/config.toml`, the deployed `agents/codex/config.toml`, which every
    provider's sandbox marks write-protected, so an agent cannot widen what the guard accepts. `gpt-6.3-astra` and
    `xhigh` are the fallback where that file cannot be read, as in a test or a fresh host.
- The default worker is `codex`, and `development-cycle` and `delegation` say to use it unless the user explicitly
    asks for another approved worker, so drift between the allowed providers is a defect rather than a tactic.
- `t3_thread_send` keeps its own rule: only a `thread:delegated-task:` child thread, which names no model.
- Keeping `pi`/`default` only was rejected because it refuses the configurations the user approved and the worker they
    want as the default. Prose-only selection was rejected because it is not enforced: an omitted field inherits the
    caller's values, and nothing in a sentence stops an agent from naming another model.

### Consequences

- Good, because an agent can use any approved worker and cannot invent a model, an effort, or a provider the user did
    not approve.
- Good, because the default worker's model and effort live in the managed Codex config, so changing the default is one
    edit there and the guard follows.
- Bad, because the approved models and efforts are written twice: in the provider settings and in the guard, whose
    constants deny rather than fall back when they disagree with a provider's settings.
- Bad, because a T3 change to the provider ids, the option ids, or the option shape needs a matching guard change; the
    refusal is the signal and the pull request that discovers it has to update the guard.
- Bad, because the guard bounds a lane's recipient, not its tool surface: enforcing the denied T3 tools on a host
    requires the furedea/dotfiles wrappers (`scripts/agy/run_agy.sh` for Antigravity and the T3-only `codex` launcher
    with `scripts/codex/filter_app_server.py` for Codex, dotfiles ADR-0059 and ADR-0060) on top of Claude's
    `permissions.deny` and `pi`'s `guard_t3_tools.py`, and any change to how T3 writes the profile or injects
    `mcp_servers.t3-code*` must be tracked by those wrappers (see ADR-0036).

Related: [Deny the T3 Code tools that write as the user in agent lanes](0036_deny_t3_code_tools_that_write_as_the_user_in_agent_lanes.md),
[Use guarded T3 MCP tools and drop the t3 thread CLI](0045_use_guarded_t3_mcp_tools_and_drop_the_t3_thread_cli.md),
[Carry lanes only on T3 Code and drop Herdr](0035_carry_lanes_only_on_t3_code_and_drop_herdr.md).
