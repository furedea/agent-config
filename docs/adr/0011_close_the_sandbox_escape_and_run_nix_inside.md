# ADR-0011: Close the sandbox escape and run Nix inside

In the context of [ADR-0009](0009_review_only_commands_that_reach_past_the_sandbox.md), which
reserves prompts for effects the sandbox cannot contain, facing sessions that read an empty
`gh` output or another ordinary failure as a sandbox denial and retried the command with the
sandbox disabled, a retry that the `Bash(dangerouslyDisableSandbox:true)` ask rule turns into a
prompt that no hook can answer, and Nix commands that needed the escape only because the daemon
socket was unreachable, we decided for closing the escape with `allowUnsandboxedCommands: false`,
for reaching the Nix daemon socket from inside the sandbox, and for keeping Herdr, Docker, and
Watchman as the only excluded tools, and against denying escapes per command in a hook, telling
agents in instructions not to escape, or moving `gh` back outside the sandbox, to remove the
source of those prompts rather than answer them one by one, accepting that a command the sandbox
cannot run now fails and is reported for the user to run with `!`, that builds the Nix daemon
performs reach the network outside the sandbox proxy as they did before, and that the ask rule
stays only as a second layer should a runtime ignore the setting.

Related: [dotfiles ADR-0038](https://github.com/furedea/dotfiles/blob/dbda061838d568c569635bbdfeee5b6ef33940d1/docs/adr/0038_close_the_sandbox_escape_and_run_nix_inside.md), [ADR-0013](0013_let_the_host_supply_the_agent_github_token.md) (who supplies the token).
