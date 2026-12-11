# ADR-0003: Register verification in native hooks

In the context of automatic verification for Claude Code and Codex, facing the
maintenance cost and CLI restrictions of a custom launcher, we decided for
synchronous native SessionStart registration, PreToolUse registration checks,
and Stop verification, and against intercepting provider startup or relying on
model-invoked registration, to capture the baseline before agent tools execute
using each provider's own lifecycle, accepting the providers' hook delivery and
failure semantics rather than claiming a filesystem enforcement boundary.

Provider session IDs let repeated starts and resumes retain the original baseline
and evidence without a launcher environment variable. When no record exists for a
resumed, cleared, or forked session, full revalidation avoids guessing its predecessor
or silently accepting previous work. Inactivity-based retention bounds abandoned
records without a parent process lease.

Both [Codex](https://developers.openai.com/codex/hooks/) and
[Claude Code](https://code.claude.com/docs/en/hooks) support synchronous command
hooks. A missing or invalid registration is explicitly denied at PreToolUse;
disabled hooks, hook startup failures, and provider-level timeouts remain subject
to native behavior. The scripts do not infer task completion from model prose.

One detail differs for Antigravity sessions driven over ACP, as in T3 Code side chats: such a session can
reach PreToolUse or Stop without a SessionStart delivery, and an ephemeral side session has no restart that
reruns one. It therefore resumes lazily at its first tool or Stop event when no registration exists, which
marks full revalidation exactly as a resumed or forked session with no predecessor record does, so no edit is
absorbed into a fresh baseline. An existing but unreadable registration still fails closed, and the other
providers keep deny-on-missing at PreToolUse.

A launcher-owned worktree baseline, written before the provider starts, was the earlier approach. It was dropped
because a custom launcher costs maintenance and is restricted by each provider's CLI, and native lifecycle hooks capture
the same baseline before any agent tool runs. What the launcher design set stays: a successful receipt is reusable only for
identical inputs, an unchanged failure stays unresolved without blocking Stop again, private state lives outside the
repository, and the policy is an execution policy, not a claim that an implementation satisfies its requirements.
Its implementation is at <https://github.com/furedea/dotfiles/tree/eaeec4d>.

Related: [dotfiles ADR-0029](https://github.com/furedea/dotfiles/blob/dbda061838d568c569635bbdfeee5b6ef33940d1/docs/adr/0029_register_verification_in_native_hooks.md).
