# Pull Requests

## Delivery Flow

For implementation tasks:

1. Inspect branch and dirty state.
2. Select the checkout and branch using [Branches and worktrees](branches.md).
3. Follow `verification` for development and verification, including path selection and assessing whether refactoring is warranted.
4. Complete the requested change and [Local Verification Before Delivery](#local-verification-before-delivery), fixing problems caused by the change. Report unrelated failures or unavailable verification without claiming success.
5. If delivery is authorized under [Authorization](../SKILL.md#authorization), commit by intent and perform the requested publication steps through the [GitHub Gateway](github_gateway.md):
    - `git fetch origin` for a public repository, or `gh-gw repo fetch --repo <owner>/<name> --branch <base>`
    - optionally `git rebase origin/<base>` before the first push when the feature branch should be refreshed onto the latest base
    - `gh-gw git push --repo <owner>/<name> --branch <branch>`
    - `gh-gw pr create --repo <owner>/<name> --base <base> --head <branch> --title "<title>" --body-file - <<'EOF' … EOF`, with a pull request body written inline
6. Merge only when the repository policy and the Gateway runtime configuration permit it: an eligible pull request may be submitted with `gh-gw pr auto-merge --repo <owner>/<name> --number <n>`. The Gateway evaluates the pull request and, if eligible, squash-merges it at the inspected head. For every other pull request, stop before merge: the user merges.

## Auto-Merge

- Call `gh-gw pr auto-merge --repo <owner>/<name> --number <n>` only for a pull request whose repository policy (`.github/auto-merge.json`) and Gateway runtime configuration allow auto-merge. The Gateway owns eligibility and the merge.
- `pending`: wait `retry_after_seconds` and call the same command again.
- `blocked` or `auto_merge_disabled`: report the outcome and leave the pull request for manual merge. Never bypass either with `gh pr merge`, `gh pr merge --auto`, or another merge path; `pr.merge` and `pr.enable_auto_merge` remain unavailable.

For explicit PR requests:

1. If the user asked for a stacked or red-green pull request, follow [Stacked / Red-Green PRs](#stacked--red-green-prs) instead of steps 2 and 3.
2. Confirm the target base branch if it is not obvious from the repo default.
3. Follow [Local Verification Before Delivery](#local-verification-before-delivery), then push the feature branch with `gh-gw git push --repo <owner>/<name> --branch <branch>`.
4. Create a normal PR with `gh-gw pr create` and a pull request body passed inline through a quoted heredoc:

    ```bash
    gh-gw pr create --repo <owner>/<name> --base main --head <branch> --title "<title>" --body-file - <<'EOF'
    <body>
    EOF
    ```

    Do not write the body to a file. The quoted `'EOF'` keeps backticks and `$` literal, so code spans in the body are never run.

## Rebase and Force-Push

- `git rebase origin/<base>` refreshes a PR branch before its first push. Non-interactive rebases onto other refs, including `--onto`, are allowed when the task needs them; reflog can undo them.
- `git rebase --continue` and `git rebase --abort` complete or recover a rebase.
- Interactive rebase is outside the default workflow.
- After rebasing a branch this task already pushed, publish it with the same `gh-gw git push`. It leases on the remote-tracking ref, as `--force-with-lease` does, so it refuses to overwrite commits pushed elsewhere. If the Gateway refuses with `lease_mismatch`, stop and ask the user.

## Pull Request Creation and Body

Write the title in English as a Conventional Commits subject stating the primary intent, and the body in Japanese per [Issue, Plan, and PR Format](issue_plan.md#issue-plan-and-pr-format). Do not use `-f`/`--fill`; commit messages do not carry this content. Keep the visible body (outside `<details>`) under 40 lines; fold long logs or tables into `<details>`. The body must include:

- A summary of what actually changed.
- Scope and blast radius: what is affected, what is dropped or could break (and key tradeoffs when a non-obvious choice was made).
- `Closes #N` only when the PR fully resolves the Issue; otherwise `Refs #N`.
- A link to the plan comment, when one exists.
- Verification evidence: what ran and its result, or what could not run.
- Material departures from the plan, or none.

Squash merges take the PR title as the commit subject and the PR body as its body (`squash_merge_commit_message: PR_BODY` in `github/repo_settings.json`), so the Japanese body becomes the default branch commit body.

## Local Verification Before Delivery

1. Do not run `verification_session.py verify` or `status`; the sandbox protects the verification records, so recording verification stays with Stop, the pre-commit hooks, and CI.
2. Run the relevant tests directly when you need evidence for a decision.
3. Let the existing pre-commit hooks run normally at commit time.
4. Refresh necessary evidence if formatting, fixes, rebase, or other changes alter inputs after a direct test run.
5. After PR creation, check CI and [review on GitHub](review_handling.md) and proceed only to the authorized stage.

Stop does not necessarily run before commit, push, or merge, so pre-commit and CI are the delivery gates. For conditions requiring manual checks, follow [Automatic Verification](../../verification/SKILL.md#automatic-verification).

## Stacked / Red-Green PRs

Use only when the user explicitly asks for a stacked pull request or red-green bug fix. Do not decide on your own that a bug deserves a stack; an ordinary fix keeps the test and implementation in one commit and one PR.

- **Red-green layers**: layer 1 `test/<subject>` holds only the reproduction test with a strict expected-failure marker (pytest `@pytest.mark.xfail(strict=True, reason=...)`, Vitest `test.fails`, Jest `test.failing`, Playwright `test.fail()`; marker and comment follow the `*-style` skill). Layer 2 `fix/<subject>` is based on layer 1, removes the marker and comment, and implements the fix. Rust, Go, and Bats have no strict marker; do not stack them. Green on layer 1 proves only that the test fails, not why; confirm the failure reason locally before publishing, as `verification` requires for Red.
- **Branches**: both layers share the kebab-case `<subject>`. On an up-to-date default branch with a clean working tree after `git fetch origin`, `gh stack init <branch>` creates and checks out layer 1 (never bare interactive `gh stack init`); `gh stack add <branch>` creates the next layer on top; `gh stack rebase` rebases layers above a changed lower layer; `gh stack view --short` reports the stack. Commit layer 1 as `test(<scope>): <subject from the specification's perspective>`, layer 2 as `fix(<scope>): ...`.
- **Publish**: push each layer with `gh-gw git push --repo <owner>/<name> --branch <branch>`, open layer 1 against the default branch and layer 2 against its parent layer with `gh-gw pr create --draft` and the PR body, then mark both ready with `gh-gw pr edit --ready`. Push follow-up commits with `gh-gw git push`; it leases on the remote-tracking ref, and `lease_mismatch` stops and asks the user.
- Never use `gh stack submit`, `push`, `sync`, or `merge`: those push with the agent's `gh` token, which cannot write, and merging (including "Merge stack") is the user's.
