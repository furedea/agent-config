# Deny GitHub writes through gh and name the gh-gw form

## Context and Problem Statement

[#291](https://github.com/furedea/agent-config/issues/291) moves every agent GitHub write to the GitHub Gateway of
[agent-platform](https://github.com/furedea/agent-platform), which agents reach through `gh-gw`. At Stage 4 the token
that the host mints into `~/.config/agent-harness/gh` reads public repositories only, and the Gateway alone holds a
write token (with `actions:write`, for `gh-gw run rerun-failed`). The gh policy table still granted reversible `gh`
writes on trusted owners' repositories, and the dangerous-Git guard let a leased `git push` of a topic branch run, so
both would run unprompted and then fail at GitHub with an authorization error that does not say what to do instead.
What should the command guards do with a `gh` write or a `git push` to GitHub now that the sink refuses both?

## Considered Options

- Deny each `gh` write and each `git push` to GitHub, naming the `gh-gw` command that performs it, or saying that the
    user acts where the Gateway has no such operation
- Drop the write grants only, so every `gh` write asks as an ungranted class C or D call
- Keep the grants and let GitHub refuse the writes
- Deny the `gh` write prefixes and `git push` in `command_permissions.json`

## Decision Outcome

Chosen option: "Deny each `gh` write and each `git push` to GitHub, naming the `gh-gw` command", because the sink
already refuses the write, so a prompt could only lead to a failure, and a denial is the one verdict whose reason
reaches the model and can name the form that works.

- `agents/hooks/rules/gh_policy.json` grants no GitHub write but a download of a trusted owner's run artifacts, and its
    `gateway` section maps every write operation the table names to its `gh-gw` command, or to `null` where the Gateway
    has none (closing, approving, labels, merging). A write the section names and no grant covers is denied; a write
    the table cannot classify still asks. A project listing rule cannot turn the denial back into an allow.
- The dangerous-Git guard denies a push whose destination, a remote's push URL or the URL itself, is on github.com,
    with `gh-gw git push --repo <owner>/<name> --branch <branch>`. The destination's host, after git's `insteadOf` and
    `pushInsteadOf` rewrites, decides, so a local path that contains `github.com` is no GitHub push, and a push that
    names no repository goes where git sends it (`pushRemote`, `remote.pushDefault`, the upstream's remote, the only
    remote, then `origin`). Any push other than the current branch or one branch to its own name (a deletion, a tag, a
    rename, a prune, or several refs), which `gh-gw` cannot make, is left to the user. A push to any other repository
    keeps the force-push and protected-branch rules.
- `gh stack submit`, `push`, and `sync` push with the same token, so their prefixes are denied on every host: a
    prefix rule cannot see `PATH`. On a host without the Gateway, a stack is published with `git push` and
    `gh pr create` instead.
- The `gh` and `git push` denials apply only where `gh-gw` is on `PATH`. A host without the Gateway, such as a server that
    `scripts/bootstrap_server.sh` sets up with a writable App token, keeps working: a `gh` write there asks as an
    ungranted call, and a push keeps the force-push and protected-branch rules.
- Reads stay as they were: `gh` and `git fetch` read public repositories, and `gh-gw` reads private ones.

### Consequences

- Good, because an agent that reaches for `gh pr create` or `git push` learns the `gh-gw` form in the same turn.
- Good, because the protection order of [Judge agent commands by their effect](0022_judge_agent_commands_by_their_effect.md)
    holds: the sink refuses, and the guard only explains.
- Bad, because the table's write judgement (targets, sent bodies and files) no longer decides anything in the shipped
    table; its tests run against a copy that grants writes again, so it stays correct for a host whose gh token can write.
- Bad, because a push to a remote that only an SSH alias or URL rewrite outside `insteadOf` maps to GitHub is not
    recognized, and fails at GitHub instead of being denied.
- Bad, because `gh pr merge`, `gh release`, and `gh workflow run` keep their `ask` prefixes, so the user can approve a
    call that then fails.

## More Information

The decision replaces the class B `gh` writes and `git push` of
[Judge agent commands by their effect](0022_judge_agent_commands_by_their_effect.md), whose other classes stand. The
read-only token itself is minted by the host, as
[Let the host supply the agent GitHub token](0013_let_the_host_supply_the_agent_github_token.md) describes.

Dropped for these reasons:

- Asking for every ungranted write: the user would approve calls that GitHub then refuses, and the prompt names no
    working form.
- Keeping the grants: the write runs unprompted and fails with GitHub's authorization error, which says nothing about
    `gh-gw`.
- Deny prefixes in `command_permissions.json`: a prefix sees only the subcommand, so it cannot tell `gh api` reads from
    writes or a push to GitHub from a push to a local repository, and its reason cannot name the `gh-gw` command for
    the call at hand.
