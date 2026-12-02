# ADR-0009: Review only commands that reach past the sandbox

In the context of an OS sandbox that confines every agent command to the worktree and temp directories, allowed
network hosts, and unreadable credential paths, and of agent git running inside the
sandbox under [ADR-0008](0008_run_agent_git_inside_the_sandbox_with_unsigned_commits.md), facing a
replay of a day's agent commands in which 56 of 58 prompts came from local commands that merely
used a shell variable or a form the precise allowlist did not list, such as `git -C $W add`,
`git commit -S`, or `sed -i ''`, while only two were real denials, we decided for letting every
command whose effects stay on the machine take any form unless a forbidden rule or the
dangerous-Git guard denies it, for keeping precise forms only for programs that reach past the
sandbox (`gh`, `curl`, and `wget`), judging a run-time word there as a plain placeholder so that
it passes only where any value would, and for asking about a run-time Git word only when it can
hide a denial (the program or subcommand, an argument of a verb judged by its options, or the
repository whose current branch an implicit push updates), and against widening the local
allowlist form by form or keeping run-time words a prompt everywhere, to reserve prompts for
effects the sandbox cannot undo, accepting that the hard denials see only literal words, so a
variable that expands to a forbidden flag of a local command such as `--no-verify` is not caught,
and that the prefixes the provider itself asks about, such as `rm`, dependency changes, and
merges, still prompt.

Two earlier policies were dropped. Permitting commands by reversibility in three tiers, judged on the canonical command
a wrapper eventually runs (allow what reflog or HEAD can undo, ask for merges, dependency changes, and uninspectable
scripts, deny credential access, global installs, system state, recursive `rm`, and Git history rewrites), predates
the sandbox, so script execution, in-place edits, and read-only inspection with globs or variables prompted dozens of
times a day without anyone inspecting them. Allowing only what the sandbox contains by listing forms (`python`, `node`,
`uv run python`, `sed -i`, `tee`, trivial builtins, read-only programs with any argument unless a redirection writes a
file) and asking about the rest still left the classifier to judge unlisted commands, and the list could not keep up
with the forms that the replay above shows. The hard denials of the first policy stay, as forbidden rules and the
dangerous-Git guard.

Related: [dotfiles ADR-0036](https://github.com/furedea/dotfiles/blob/dbda061838d568c569635bbdfeee5b6ef33940d1/docs/adr/0036_review_only_commands_that_reach_past_the_sandbox.md).
