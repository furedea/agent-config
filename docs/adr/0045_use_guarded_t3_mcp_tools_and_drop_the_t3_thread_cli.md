# Use guarded T3 MCP tools and drop the t3 thread CLI

## Context and Problem Statement

The previous lane transport decision handed approved lanes to T3 Code threads through the `t3 thread`
shell CLI, because the CLI could start a thread with an explicit provider, send it a message, and wait
for a reply. Running that CLI required the only unsandboxed command family in the settings, a command
grammar and per-session thread ownership record in the hooks, and a post-tool-use filter that recorded
launched thread ids. T3 Code also exposes delegation through its `t3-code` MCP tools: `orchestrator_capabilities`,
`delegate_task`, `t3_thread_launch`, `t3_thread_send`, `task_status`, and `t3_thread_wait`. Which interface should hand
approved lanes to their threads, with the lanes still in the UI the human already watches rather than a
terminal multiplexer on one machine?

## Considered Options

- Keep the `t3 thread` CLI with its sandbox exclusion, command guard, and thread ownership record
- Use T3's guarded MCP tools for delegation and remove the `t3 thread` CLI path
- Use T3's MCP thread tools without a delegation guard

## Decision Outcome

Chosen option: "Use T3's guarded MCP tools for delegation and remove the `t3 thread` CLI path",
because it keeps every lane in the T3 Code UI the human already watches while removing an unsandboxed
command family and a second parser and ownership record from the harness.

- `agents/t3_tools.json` allows `delegate_task`, `task_cancel`, `t3_thread_launch`, and
    `t3_thread_send` in its delegation group. It denies `create_threads`, `t3_thread_start`,
    `t3_thread_fork`, `t3_thread_configure`, `t3_thread_interrupt`, `t3_pending_request_respond`, and
    the unused attachment upload, queue, pending-request, thread-transfer, theme, environment, and
    list-scheduled-task tools.
- `guard_delegation.py` requires an explicit approved worker, model, and effort
    ([Allow only approved delegation workers](0046_allow_only_approved_delegation_workers.md)) for
    `delegate_task`, `t3_thread_launch`, and the denied `create_threads`, whether a provider names the tool directly,
    with an MCP prefix, or through a `tool_call` wrapper. It allows `t3_thread_send` only when
    `threadId` starts with `thread:delegated-task:` and has a non-empty suffix, the ids T3 creates for
    `delegate_task` child threads; `t3_thread_configure` is denied, so a child keeps its approved worker.
    `task_cancel` and the read and wait tools remain allowed.
- `agents/hooks/rules/pre_tool_use.json` and `agents/hooks.json` route `t3_thread_send` to
    `guard_delegation.py` for every provider.
- The `t3 thread` command permission allow rules, the `t3 thread *` sandbox exclusion,
    `t3_thread.py`, `t3_ownership.py`, the verification hooks' ownership check and confirmation, the
    `t3` literal-word program, and the `Bash(t3 thread start *)` post-tool-use filter are removed.
    `allowed_commands.json` makes the `t3` program ask-unlisted, so every `t3` call, including a bare
    `t3 thread` call, asks for review.
- Migrating `evals/delegation` from its fake `t3 thread` CLI to a fake MCP server is deferred to a
    follow-up pull request (PR 2). Until then those evals describe the retired CLI and are not live
    instructions.

Keeping the CLI was rejected because it kept an unsandboxed program, shell grammar, and per-session
ownership record whose protections the guarded MCP tools already provide through settings and
`guard_delegation.py`. Unguarded MCP tools were rejected because `t3_thread_send` could then message
any existing user thread and `t3_thread_launch` could inherit an omitted provider or model.

### Consequences

- Good, because one fewer command family runs outside the sandbox, and the harness drops a command
    grammar, a per-session ownership record, and a post-tool-use filter.
- Good, because lanes stay in the T3 Code UI on the desktop and phone while bounded by the same
    settings, guard, hooks, and sandbox.
- Bad, because lanes depend on T3's MCP tool contract and on its `thread:delegated-task:` child id
    prefix; a T3 change there needs a classification and guard update.
- Bad, because `evals/delegation` still models the retired CLI until PR 2 migrates it.
- Bad, because T3 worktrees under `~/.t3/worktrees` still need `cleanup_worktrees.py`.

Related: [Carry lanes only on T3 Code and drop Herdr](0035_carry_lanes_only_on_t3_code_and_drop_herdr.md),
[Deny the T3 Code tools that write as the user in agent lanes](0036_deny_t3_code_tools_that_write_as_the_user_in_agent_lanes.md).
