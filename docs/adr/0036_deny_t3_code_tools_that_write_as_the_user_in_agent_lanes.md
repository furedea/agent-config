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
    and secrets, spawning threads outside delegation and steering existing threads, attachment uploads, unused T3 reads,
    scheduling including `list_scheduled_tasks`, device control, and the preview tools that act on a page or run code in
    it (`preview_act`, `preview_click`, `preview_type`, `preview_press`, `preview_select`, `preview_drag`,
    `preview_upload`, `preview_evaluate`, `preview_dialog`), because the preview browser may hold the user's login and
    could reach GitHub as the user around the denied tools. Reads, watching, linking, notification, the viewing preview
    tools, `delegate_task` and `t3_thread_launch` (bounded by `guard_delegation.py` to the approved workers of
    [Allow only approved delegation workers](0046_allow_only_approved_delegation_workers.md), revising the old
    rejection of `delegate_task` in [Use guarded T3 MCP tools and drop the t3 thread CLI](0045_use_guarded_t3_mcp_tools_and_drop_the_t3_thread_cli.md)),
    `t3_thread_send` (allowed only to `thread:delegated-task:` child threads), and `task_cancel` (allowed without
    per-task-ID filtering so a caller can stop delegates it started, accepting that a lane with another task's ID could
    cancel it) stay allowed; `t3_thread_interrupt`, `t3_thread_configure`, and `t3_pending_request_respond` remain denied.
- The MCP server tools `t3_mcp_server_update` and `t3_mcp_servers_read` are denied with the changes to T3 itself and
    secrets. MCP servers run outside every provider's sandbox, so a lane that can add or change one can run any program
    outside its sandbox. The read hides only stored secrets and returns other `env`, `args`, `url`, and `headers` values
    as written, which may hold tokens.
- Claude's `permissions.deny` lists the denied tools as `mcp__t3-code__<tool>`; a test keeps the two equal.
- `pi` has no `permissions.deny` and receives the `t3-code` MCP tools from T3 Code, so `guard_t3_tools.py`
    enforces the same denied list on every provider's PreToolUse path as defense in depth. It reads the deployed
    `hooks/rules/t3_denied_tools.json`, which a test keeps equal to `agents/t3_tools.json`, matches direct,
    MCP-prefixed, and `tool_call`-wrapped tool names, and fails closed on an unresolved wrapper. This lets `pi` act
    as both worker and orchestrator without reaching the denied tools.
- `agents/antigravity/settings.json` is the single source of Antigravity's permissions. Its `permissions.deny` lists
    the same tools as `mcp(t3-code/<tool>)`, the `mcp(<server>/<tool>)` rule form of Antigravity CLI 1.5.21, in the
    order of `agents/t3_tools.json`; a test keeps the two equal. A lane may run on Antigravity, so these
    rules bound a delegated Antigravity thread as well as one the user starts there.
- This repository alone does not reach those threads: T3 Code 0.1.13 starts Antigravity with its own profile and, at
    each start, overwrites `<profile>/antigravity-acp/settings.json` with the authentication settings only. The
    `agy` wrapper of furedea/dotfiles applies the rules instead
    ([furedea/dotfiles#557](https://github.com/furedea/dotfiles/issues/557)): right before `agy acp` starts,
    `scripts/agy/run_agy.sh` merges `permissions` of `~/.gemini/antigravity-cli/settings.json` into the profile
    settings and links `hooks.json` into the profile.
- A test reads the tool table of the installed T3 Code and fails for an unclassified or removed tool, so a T3 upgrade
    has to be classified before it is used. It skips only when `t3` is not installed, so it protects the host that
    upgrades T3 and not CI; an installed `t3` whose bundle cannot be read fails it.
- The bootstrap script keeps these denials when the host's `claude_settings_override.json` replaces the `deny`
    array.
- Codex T3 threads are bound through the T3-only `codex` launcher in furedea/dotfiles, paralleling
    `scripts/agy/run_agy.sh` for Antigravity. furedea/dotfiles#626 (dotfiles ADR-0059) runs T3 Code's `codex` inside
    the outer `srt` sandbox through `providerPackages`: T3's `danger-full-access` then disables only Codex's inner
    Seatbelt, so linked-worktree `.git` writes work while dotfiles' denies keep `.git/hooks`, `.git/config`, and
    `gh-gw` protection; terminal `codex` stays unwrapped. furedea/dotfiles#628 (dotfiles ADR-0060) interposes
    `scripts/codex/filter_app_server.py` (using `python315`) on `codex app-server` stdio JSON-RPC; the filter bakes
    `agents/t3_tools.json`'s `.denied` list plus `tool_call` into the launcher from the pinned agent-config input at
    Nix build time and forces them into `disabled_tools` (and strips them from `enabled_tools`) of every
    `mcp_servers.t3-code*` entry on `thread/start`, `thread/resume`, `thread/fork`, and the other requests T3 Code uses
    to overwrite the file's filtering. T3 lanes therefore run on `pi`, `codex`, `claudeAgent`, or `antigravity`.

Prose only was rejected because it is not enforced. Waiting for T3 was rejected because it leaves the path open
meanwhile; no request is made to pingdotgg/t3code, and this decision is revisited if T3 separates the login or lets
user config disable the tools of the server it injects.

### Consequences

- Good, because a Claude, Antigravity, `pi`, or Codex lane cannot create, merge, or approve as the user, and a new T3
    tool cannot be used unclassified.
- Bad, because a Claude, Antigravity, `pi`, or Codex lane cannot use T3's PR tools for writes and uses `gh`, and every
    T3 upgrade may need a classification.
- Bad, because the allowed `open`, `navigate`, and `snapshot` preview tools run in T3's preview browser, outside the
    Claude sandbox's network allowlist, so a lane could still load a URL or read a page through them; the owner accepted
    this because they cannot act on a page.
- Bad, because the Antigravity and Codex rules reach a T3 thread only through furedea/dotfiles wrappers
    (`scripts/agy/run_agy.sh` and the T3-only `codex` launcher with `scripts/codex/filter_app_server.py`), which have
    to follow any change in how T3 writes the profile or injects `mcp_servers.t3-code*`.

Related: [ADR-0035](0035_carry_lanes_only_on_t3_code_and_drop_herdr.md),
[ADR-0031](0031_own_the_harness_protection_and_agent_github_policy_in_the_source.md),
[Use guarded T3 MCP tools and drop the t3 thread CLI](0045_use_guarded_t3_mcp_tools_and_drop_the_t3_thread_cli.md).
