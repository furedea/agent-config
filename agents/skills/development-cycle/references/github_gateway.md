# GitHub Gateway

`gh-gw` is the only path for GitHub writes and for reading private repositories. It holds no
token: it sends one typed operation to the GitHub Gateway over the socket named by
`GITHUB_GATEWAY_SOCKET`, and the Gateway checks repository owner, branch, secrets, and budget
before acting, so every `gh-gw` call runs without a prompt. Each call names its repository with
`--repo <owner>/<name>`; `gh-gw <command> --help` lists the options. The agent's `gh` token reads
public repositories only: `gh` and `git fetch` still read them, while the command guard denies
every `gh` write and every `git push` to GitHub and names the `gh-gw` command instead.

| Step                    | `gh-gw`                                                                                               | `gh` (public repositories, reads only) |
| ----------------------- | ----------------------------------------------------------------------------------------------------- | -------------------------------------- |
| Push a branch           | `gh-gw git push --repo <repo> --branch <branch>`                                                      | none                                   |
| Fetch from GitHub       | `gh-gw repo fetch --repo <repo> --branch <branch>`                                                    | `git fetch origin`                     |
| Open a PR               | `gh-gw pr create --repo <repo> --base <base> --head <branch> --title "<title>" --body-file - <<'EOF'` | none                                   |
| Edit or comment on a PR | `gh-gw pr edit` (`--ready`, `--draft`), `gh-gw pr comment`                                            | none                                   |
| Read a PR               | `gh-gw pr read --repo <repo> --number <n> --include checks,reviews,review-comments`                   | `gh pr view`, `gh pr checks`, `gh api` |
| Auto-merge a PR         | `gh-gw pr auto-merge --repo <repo> --number <n>`                                                      | none                                   |
| Issues and comments     | `gh-gw issue create`, `gh-gw issue edit`, `gh-gw issue comment`, `gh-gw comment edit`                 | `gh issue view`, `gh api`              |
| Review threads          | `gh-gw review-thread reply`, `gh-gw review-thread resolve`                                            | `gh api`                               |
| CI runs                 | `gh-gw run list`, `gh-gw run view`, `gh-gw run logs`, `gh-gw run rerun-failed`                        | `gh run view`, `gh run list`           |

- `gh-gw git push` leases on the remote-tracking ref, as `--force-with-lease` does, so the same
    command publishes a rebased branch; pass `--lease <oid>` only to name the expected tip
    yourself. If the Gateway refuses with `lease_mismatch`, stop and ask the user.
- `gh-gw run rerun-failed` re-runs the failed jobs of a run on a branch the App pushed; the
    Gateway alone holds the `actions:write` permission it needs.
- Exit code 1 is the Gateway's refusal: report its `code` and message, and do not retry the same
    operation another way. Exit code 2 is a command line to fix. Exit code 3 means the Gateway
    could not be reached: stop and report it, since no other path can write.
- The `furedea-agent` App holds no `workflows` permission, so the Gateway holds a push of a branch
    that changes `.github/workflows/` for the owner's step-up approval: `gh-gw git push` exits 4,
    prints the approval id, and pushes nothing yet. Report the id and the owner's command
    `github-gateway admin --config ~/.config/agent-platform/github-gateway.json approve <id>`
    (Touch ID or password), then wait; the Gateway pushes after the owner approves. Confirm with
    `gh-gw approval status --repo <repo> <id>`, and if it shows the approval denied or expired,
    report that instead of retrying another way. A lane stops as
    [delegation](../../delegation/SKILL.md) describes.
- `gh-gw pr auto-merge --repo <owner>/<name> --number <n>` asks the Gateway to evaluate a pull
    request against its repository policy and runtime configuration and, when eligible, squash-merge
    it at the inspected head commit; the caller names no SHA, merge method, or policy. Exit code 0
    means the Gateway answered `merged`, `pending`, or `blocked`; exit code 1 is a refusal such as
    `auto_merge_disabled` (auto-merge is disabled in the Gateway's runtime configuration).
    `--json` before the subcommand prints the protocol response as one JSON line
    (`op: "pr.auto_merge"`). Report a refusal's `code` and message and do not merge another way.
    - `merged`: the pull request was squash-merged; report the resulting `merge_sha` and `level`.
    - `pending`: not merged yet; call the same command again after `retry_after_seconds`.
    - `blocked`: hard blocks or policy require human review; report the `reasons` and leave the merge
        to the user.
    - `auto_merge_disabled`: the Gateway does not permit auto-merge; leave the merge to the user and
        do not bypass it.
- `gh-gw` has no caller-chosen merge, no enable-auto-merge, and no check watcher: only the policy-
    judged `pr auto-merge` merges, and everything else stays with the user. [CI handling](ci_handling.md)
    watches checks with `gh pr checks <n> --watch` where `gh` can read.
- Operations `gh-gw` does not offer, such as closing a pull request, approving it, or creating a
    label, are left to the user.
