# ADR-0008: Run agent git inside the sandbox with unsigned commits

In the context of Claude Code agents that commit and push through the sandbox described in
[ADR-0009](0009_review_only_commands_that_reach_past_the_sandbox.md), facing commit signing that cannot
reach the SSH agent inside the sandbox and therefore kept `git commit` and its neighbors excluded,
so that repository git hooks also ran outside the sandbox and an agent could run code there by
editing `lefthook.yml`, a script a hook calls, or build settings that a hook's tool reads, we
decided for leaving agent commits and tags unsigned through the Claude environment, running agent
git and its hooks inside the sandbox, and authenticating pushes with the agent GitHub App token,
and against keeping git outside the sandbox while disabling or guarding hooks, wrapping hooks in a
separate sandbox runtime, or signing inside the sandbox through the SSH agent socket, to keep the
hooks' quality checks automatic while no repository-controlled code runs outside the sandbox,
accepting that agent branch commits carry no user signature, that main stays signed only because
agent changes reach it through squash merges that GitHub signs, which the dangerous-Git guard
enforces by refusing pushes to main, and that the user's own commits keep signing and hooks.

Related: [dotfiles ADR-0035](https://github.com/furedea/dotfiles/blob/dbda061838d568c569635bbdfeee5b6ef33940d1/docs/adr/0035_run_agent_git_inside_the_sandbox_with_unsigned_commits.md), [ADR-0013](0013_let_the_host_supply_the_agent_github_token.md) (who supplies the token).
