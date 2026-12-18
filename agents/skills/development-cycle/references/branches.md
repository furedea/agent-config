# Branches and Worktrees

Implementation starts only after the user approves the plan (see [Issues and plans](issue_plan.md)). Each lane of the approved plan then runs in its own task worktree and session, so lanes never share a checkout and the user's checkout stays untouched.

Choose the workspace in this order:

1. If this session already runs in a task worktree on a non-default branch for this task, stay there.
2. If the user explicitly asks to stay in the current checkout, create the task branch there with `git switch -c <branch>`, unless that would overwrite or mix unrelated changes.
3. If T3 Code is available, as its prerequisites define (`orchestrator_capabilities` confirms `pi` is available, and the installed `cleanup_worktrees.py` covers `~/.t3/worktrees`), hand each lane to a new T3 thread in its own task worktree, as [delegation](../../delegation/SKILL.md) describes. T3 Code is the only transport.
4. If T3 Code delegation tools are unavailable, start no lane: report the reason to the user and stop.
5. If the target branch is already checked out in another worktree, use that worktree or choose a different branch name. Do not force-checkout the same branch in two places.

Lane rules for every transport:

- Pass the self-contained brief directly through `delegate_task` (same or multi-repo project) or `t3_thread_launch` (external repo project); the brief follows [delegation](../../delegation/SKILL.md): the Issue body and the approved plan text, not only their numbers or links, the lane scope, delivery authority (commit, push, and open a PR; never merge), and the reply format.
- Learn that the lane finished by waiting right after starting it. The parent does not relay or answer approval prompts; the wait and the lane's foreground CI wait follow [delegation](../../delegation/SKILL.md).
- The lane runs the whole loop: implements itself, or hands the implementation to the Codex companion when the user asks for that, then verifies, commits, pushes, and opens the PR. The brief carries the complete companion command. Code review follows [Review handling](review_handling.md); workflow-file pushes follow [GitHub Gateway](github_gateway.md), which holds those rules.
- The lane never sends a message to the parent's session: text arriving there is indistinguishable from the user's own input.
- The default worker is `codex` with model `gpt-6.3-astra` and `reasoningEffort` `xhigh`, the values `agents/codex/config.toml` sets. Start every lane on it: never switch worker, model, or effort on preference, context, or convenience, and use another approved worker only when the user explicitly asks for it.
- `guard_delegation.py` admits four explicit combinations only: `pi` with model `default`; `codex` with the model and `model_reasoning_effort` of the managed `~/.codex/config.toml`; `claudeAgent` with `claude-opus-5-5` and `effort` `high`; and `antigravity` with `gemini-4-neon` and `thought_level` `high`. It refuses an omitted, unknown, or conflicting provider, a wrong or missing model, and a missing or wrong effort, so no lane drifts into an unapproved recipient.
- A variable inside a `gh api` endpoint must be double-quoted (`gh api "repos/o/$r/..."`); unquoted expansions ask.
- A linked worktree session cannot write another repository's `.git`, and this session cannot fetch another repository for it, so the lane fetches and rebases onto its base before editing.
- Merged task worktrees and branches, in this repository and every repository with a task worktree under `~/.t3/worktrees`, are removed by the parent running `cleanup_worktrees.py` by its absolute path with the home directory expanded, as shown in the rendered `excludedCommands` entry, after the user merges, or at the next Claude session start (`--dry-run` previews): only when a merged pull request's head is the branch tip and the tree is clean, and the primary checkout's `main` then fast-forwards. Do not remove lane worktrees by hand or pull by hand. An abandoned worktree is the user's to remove. Moving and repairing worktrees stay outside the agent workflow.
- When updating `main` itself, use `git pull --ff-only` in the main worktree. Do not use `git pull --rebase origin main` for the base branch.
- For a requested stacked pull request, `gh stack init` and `gh stack add` create the layer branches; the branch name format below applies to each layer. See [Stacked / Red-Green PRs](pull_request.md#stacked--red-green-prs).

## Branch Names

Format `<type>/<kebab-subject>`:

- `<type>` is the Conventional Commits type that would be used for the primary commit: `feat`, `fix`, `refactor`, `perf`, `docs`, `test`, `build`, `ci`, `chore`, `style`, or `revert`.
- `<kebab-subject>` is lowercase ASCII, hyphen-separated, derived from the imperative commit subject with no scope.
- Omit Conventional Commits scope from branch names.
- Append `-2`, `-3`, etc. if a local or remote branch already exists.

Examples: `feat/jwt-refresh-token-rotation`, `fix/parser-empty-input`, `refactor/extract-query-builder`, `docs/clarify-install-steps`.
