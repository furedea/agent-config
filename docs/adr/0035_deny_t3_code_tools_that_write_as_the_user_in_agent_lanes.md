# Deny the T3 Code tools that write as the user in agent lanes

## Context and Problem Statement

T3 Code gives each thread an MCP server, `t3-code`, whose tools write to GitHub with the user's own login. A lane
that called `pull_request_create` made the user the author of furedea/agent-config#301 and
furedea/reusable-workflows#40, and `pull_request_merge` and `pull_request_review` are reachable the same way. This
is a second write path that bypasses the `furedea-agent` App and the Gateway of #291. T3 offers no setting that gives
the agent tools another login, and `t3-code` is a reserved name that `mcpServers` cannot remove.

## Considered Options

- Deny the tools in the agent settings, classified in one file that a test compares with the installed T3 Code
- Tell lanes in prose not to use them
- Wait for T3 Code to separate the login

## Decision Outcome

Chosen option: "Deny the tools in the agent settings, classified in one file that a test compares with the installed
T3 Code", because the guarantee has to sit in settings and code, not in a sentence a lane may ignore.

- `agents/t3_tools.json` holds the decision for every tool. The denied groups are GitHub writes, changes to T3 itself
    and secrets, spawning and steering threads, scheduling, and device control. Reads, watching, linking, notification,
    and preview stay allowed.
- Claude's `permissions.deny` lists the denied tools as `mcp__t3-code__<tool>`; a test keeps the two equal.
- A test reads the tool table of the installed T3 Code and fails for an unclassified or removed tool, so a T3 upgrade
    has to be classified before it is used. It skips only when `t3` is not installed, so it protects the host that
    upgrades T3 and not CI; an installed `t3` whose bundle cannot be read fails it.
- The bootstrap script keeps these denials when the host's `claude_settings_override.json` replaces the `deny`
    array.
- Codex is not covered: T3 sets `disabled_tools` of `mcp_servers.t3-code` for each thread, and that value replaces
    any `disabled_tools` in `config.toml`. The Codex side stays open until the Issue settles another way.

Prose only was rejected because it is not enforced. Waiting for T3 was rejected because it leaves the path open
meanwhile; the request to pingdotgg/t3code stays, and this decision is dropped when T3 separates the login.

### Consequences

- Good, because a lane cannot create, merge, or approve as the user, and a new T3 tool cannot be used unclassified.
- Bad, because a lane cannot use T3's PR tools for writes and uses `gh`, and every T3 upgrade may need a
    classification.
- Bad, because Codex lanes can still call the denied tools until a separate decision.

Related: [ADR-0031](0031_own_the_harness_protection_and_agent_github_policy_in_the_source.md),
[ADR-0028](0028_hand_approved_lanes_to_t3_code_threads.md).
