# GitHub Gateway

Only `gh-gw` can write to GitHub and read private repositories. It holds no token. Each GitHub
operation names its repository with `--repo <owner>/<name>` and goes to the Gateway over
`GITHUB_GATEWAY_SOCKET`. The Gateway checks the owner, branch, secrets, and budget. The agent's
`gh` token reads public repositories only. The guard blocks `gh` writes and direct GitHub pushes.
Run `gh-gw <command> --help` for options.

| Step                    | `gh-gw`                                                                                               | `gh` (public repositories, reads only) |
| ----------------------- | ----------------------------------------------------------------------------------------------------- | -------------------------------------- |
| Push a branch           | `gh-gw git push --repo <repo> --branch <branch>`                                                      | none                                   |
| Fetch from GitHub       | `gh-gw repo fetch --repo <repo> --branch <branch>`                                                    | `git fetch origin`                     |
| Open a PR               | `gh-gw pr create --repo <repo> --base <base> --head <branch> --title "<title>" --body-file - <<'EOF'` | none                                   |
| Edit or comment on a PR | `gh-gw pr edit` (`--ready`, `--draft`), `gh-gw pr comment`                                            | none                                   |
| Read a PR               | `gh-gw pr read --repo <repo> --number <n> --include checks,reviews,review-comments`                   | `gh pr view`, `gh pr checks`, `gh api` |
| Check PR eligibility    | `gh-gw pr auto-merge --repo <repo> --number <n> --dry-run`                                            | none                                   |
| Issues and comments     | `gh-gw issue create`, `gh-gw issue edit`, `gh-gw issue comment`, `gh-gw comment edit`                 | `gh issue view`, `gh api`              |
| Review threads          | `gh-gw review-thread reply`, `gh-gw review-thread resolve`                                            | `gh api`                               |
| CI runs                 | `gh-gw run list`, `gh-gw run view`, `gh-gw run logs`, `gh-gw run rerun-failed`                        | `gh run view`, `gh run list`           |

- `gh-gw git push` leases on the remote-tracking ref, as `--force-with-lease` does, so the same
    command publishes a rebased branch; pass `--lease <oid>` only to name the expected tip
    yourself. If the Gateway refuses with `lease_mismatch`, stop and ask the user.
- `gh-gw run rerun-failed` re-runs the failed jobs of a run on a branch the App pushed; the
    Gateway alone holds the `actions:write` permission it needs.
- On refusal (exit 1), report the error code and message and stop. Never retry by another route.
    Fix command-line errors (exit 2). Stop and report local or communication failures (exit 3).
- `gh-gw` has no caller-chosen merge and no check watcher: [CI handling](ci_handling.md) watches
    checks with `gh pr checks <n> --watch` where `gh` can read.
- Operations `gh-gw` does not offer, such as closing a pull request, approving it, or creating a
    label, are left to the user.

## Inline owner confirmation

The Gateway uses `OwnerVerifier` during the original request. Cancellation, timeout, or an
unavailable verifier returns `owner_not_verified`.

For changes under `.github/workflows/**`, run the usual `gh-gw git push`. The owner confirms inline.
Wait for the command's result. A refusal leaves the branch unpushed.

### Issue dispatch

Only dispatch work when authorized. Prefer `agent:run` for independent new tasks that do not touch
`.github/workflows/**`, especially parallel or unattended batches. Do not use `agent:run` for:

- Changes under `.github/workflows/**`: unattended `gh-gw git push` times out waiting for inline
    owner confirmation. Use `delegate_task` to verify and commit locally, then run `gh-gw git push`
    from the interactive session once the owner is ready (or ask the owner to push when remote).
- Follow-up fixes to an existing pull request: `issue_to_pr` opens a new branch and PR. Use
    `delegate_task` on the existing branch instead (pushing directly unless `.github/workflows/**`
    changed).

1. Run `gh-gw issue create` without `agent:run`. It returns the URL without owner confirmation
    (`--json` includes the number). The Gateway refuses that label at creation with `agent_run_on_create`.
2. Finish title, body, and sub-issue edits first. Then use the label-only request
    `gh-gw issue edit --repo <repo> --number <n> --add-label agent:run` for inline confirmation.
    Mixing content edits into this request returns `invalid_request`.

If the owner cannot confirm inline, for example when remote, share the existing Issue URL
so the owner can add `agent:run` on GitHub. Do not recreate the Issue.

## Configuration and auto-merge

- `gh-gw config show` displays redacted effective settings and `gh-gw config validate` checks them.
    Both read `~/.config/agent-platform/auto_merge.json` locally, falling back to
    `~/.config/agent-platform/github_gateway.json`. Use `--config <path>` to select a file.
    `gh-gw config schema` prints the policy schema. Add `--config github_gateway.json` for the service
    schema. These commands need no socket and do not change the running Gateway.
- `gh-gw pr auto-merge --repo <repo> --number <n> --dry-run` evaluates the running Gateway's policy
    without writing to GitHub. It reports `eligible`, `pending`, or `blocked`. Disabled policy returns
    `auto_merge_disabled`. Without `--dry-run`, the command can update a branch or squash-merge the
    inspected head. Use that form only for an explicitly authorized Gateway merge. Report `merged`
    with its `merge_sha`. On `pending`, wait `retry_after_seconds` before retrying. Report a block
    or refusal and stop.
- Where shared CI is enabled, leave execution to `reusable-workflows`. `review-gate.yml` checks
    approval or eligibility and `auto-merge.yml` rechecks eligibility before `furedea-auto-merge`
    acts. The pinned `reusable-workflows/config/auto_merge.json` is the single source of CI policy.
    Do not copy it into individual repositories.
