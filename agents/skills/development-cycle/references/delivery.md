# Git Delivery

For implementation tasks:

1. Inspect branch and dirty state.
2. Select the checkout and branch using [Branches and worktrees](branches.md).
3. Follow `tsdd` for development and verification, including path selection and assessing whether refactoring is warranted.
4. Complete the requested change and [Local Verification Before Delivery](#local-verification-before-delivery), fixing problems caused by the change. Report unrelated failures or unavailable verification without claiming success.
5. If delivery is authorized under [Authorization](../SKILL.md#authorization), commit by intent and perform the requested publication steps through the [GitHub Gateway](#github-gateway):
    - `git fetch origin` for a public repository, or `gh-gw repo fetch --repo <owner>/<name> --branch <base>`
    - optionally `git rebase origin/<base>` before the first push when the feature branch should be refreshed onto the latest base
    - `gh-gw git push --repo <owner>/<name> --branch <branch>`
    - `gh-gw pr create --repo <owner>/<name> --base <base> --head <branch> --title "<title>" --body-file - <<'EOF' … EOF`, with a [pull request body](#pull-request-body) written inline
6. Stop before merge: the user merges. The agent's `gh` token cannot write and `gh-gw` has no merge, so no agent command merges a pull request.

For explicit PR requests:

1. If the user asked for a stacked or red-green pull request, follow [Stacked pull requests](stacked_prs.md) instead of steps 2 and 3.
2. Confirm the target base branch if it is not obvious from the repo default.
3. Follow [Local Verification Before Delivery](#local-verification-before-delivery), then push the feature branch with
    `gh-gw git push --repo <owner>/<name> --branch <branch>`.
4. Create a normal PR with `gh-gw pr create` and a [pull request body](#pull-request-body) passed
    inline through a quoted heredoc:

    ```bash
    gh-gw pr create --repo <owner>/<name> --base main --head <branch> --title "<title>" --body-file - <<'EOF'
    <body>
    EOF
    ```

    Do not write the body to a file. The quoted `'EOF'` keeps backticks and `$` literal, so code
    spans in the body are never run.

For rebase and force-push:

- `git rebase origin/<base>` refreshes a PR branch before its first push. Non-interactive rebases onto other refs, including `--onto`, are allowed when the task needs them; reflog can undo them.
- `git rebase --continue` and `git rebase --abort` complete or recover a rebase.
- Interactive rebase is outside the default workflow.
- After rebasing a branch this task already pushed, publish it with the same `gh-gw git push`. It leases on the
    remote-tracking ref, as `--force-with-lease` does, so it refuses to overwrite commits that were pushed elsewhere.
    If the Gateway refuses with `lease_mismatch`, stop and ask the user.

## GitHub Gateway

`gh-gw` is the only path for GitHub writes and for reading private repositories. It holds no
token: it sends one typed operation to the GitHub Gateway over the socket that
`GITHUB_GATEWAY_SOCKET` names, and the Gateway checks the repository owner, branch, secrets, and
budget before acting, so every `gh-gw` call runs without a prompt. Each call names its repository
with `--repo <owner>/<name>`; `gh-gw <command> --help` lists the options. The agent's `gh` token
reads public repositories only: `gh` and `git fetch` still read them, while the command guard
denies every `gh` write and every `git push` to GitHub and names the `gh-gw` command instead.

| Step                    | `gh-gw`                                                                                               | `gh` (public repositories, reads only) |
| ----------------------- | ----------------------------------------------------------------------------------------------------- | -------------------------------------- |
| Push a branch           | `gh-gw git push --repo <repo> --branch <branch>`                                                      | none                                   |
| Fetch from GitHub       | `gh-gw repo fetch --repo <repo> --branch <branch>`                                                    | `git fetch origin`                     |
| Open a PR               | `gh-gw pr create --repo <repo> --base <base> --head <branch> --title "<title>" --body-file - <<'EOF'` | none                                   |
| Edit or comment on a PR | `gh-gw pr edit` (`--ready`, `--draft`), `gh-gw pr comment`                                            | none                                   |
| Read a PR               | `gh-gw pr read --repo <repo> --number <n> --include checks,reviews,review-comments`                   | `gh pr view`, `gh pr checks`, `gh api` |
| Issues and comments     | `gh-gw issue create`, `gh-gw issue edit`, `gh-gw issue comment`, `gh-gw comment edit`                 | `gh issue view`, `gh api`              |
| Review threads          | `gh-gw review-thread reply`, `gh-gw review-thread resolve`                                            | `gh api`                               |
| CI runs                 | `gh-gw run list`, `gh-gw run view`, `gh-gw run logs`, `gh-gw run rerun-failed`                        | `gh run view`, `gh run list`           |

- `gh-gw git push` leases on the remote-tracking ref, as `--force-with-lease` does, so the same
    command publishes a rebased branch; pass `--lease <oid>` only to name the expected tip yourself.
- `gh-gw run rerun-failed` re-runs the failed jobs of a run on a branch the App pushed; the Gateway
    alone holds the `actions:write` permission it needs.
- Exit code 1 is the Gateway's refusal: report its `code` and message, and do not retry the same
    operation another way. Exit code 3 means the Gateway could not be reached: stop and report it,
    since no other path can write. Exit code 2 is a command line to fix.
- The `furedea-agent` App holds no `workflows` permission, so the Gateway holds a push of a branch
    that changes `.github/workflows/` for the owner's step-up approval: `gh-gw git push` exits 4,
    prints the approval id, and pushes nothing yet. Report the id and the owner's command
    `github-gateway admin --config ~/.config/agent-platform/github-gateway.json approve <id>`
    (Touch ID or password), then wait; the Gateway pushes after the owner approves. Confirm with
    `gh-gw approval status --repo <repo> <id>`, and if it shows the approval denied or expired,
    report that instead of retrying another way. A lane stops as
    [delegation](../../delegation/SKILL.md) describes.
- `gh-gw` has no merge and no check watcher: merging stays with the user, and
    [Wait for CI](#wait-for-ci) watches checks with `gh pr checks <n> --watch` where `gh` can read.
- Operations `gh-gw` does not offer, such as closing a pull request, approving it, or creating a
    label, are left to the user.

## Pull Request Body

Write the title in English as a Conventional Commits subject stating the primary intent, and the
body in the [Issue, Plan, and PR Format](issue_plan.md#issue-plan-and-pr-format).
Do not use `-f`/`--fill`; commit messages do not carry this content. The body must include:

- A summary of what actually changed.
- `Closes #N` only when the PR fully resolves the Issue; otherwise `Refs #N`.
- A link to the plan comment, when one exists.
- Verification evidence: what ran and its result, or what could not run.
- Material departures from the plan, or none.

Squash merges take the PR title as the commit subject and the PR body as its body
(`squash_merge_commit_message: PR_BODY` in `github/repo_settings.json`), so the Japanese body
becomes the default branch commit body.

For what the PR body owns relative to the Issue and plan, follow
[Information Placement](../../source-of-truth/SKILL.md#information-placement).

## Wait for CI

After every push, wait for the PR's checks before handling review findings or reporting.
A repository with no PR CI workflow has nothing to wait for here; a missing run in such a
repository is not a failure.

1. Wait for the PR's checks with the single command `gh pr checks <n> --watch`, with no loop,
    command substitution, or `sleep` around it: such a wrapper makes the command guard ask. An
    interactive session runs it as one blocking background command and takes its completion
    notification. A delegated lane runs it in the foreground (Bash timeout at its maximum,
    600000 ms) and re-runs the same command until the checks finish: ending the turn while CI runs
    makes the lane look `done` to its parent. Do not poll: one blocking command is fine; repeated
    manual checks across turns are not.
2. The checks register shortly after the push, and the command watches only the checks registered so
    far for the PR head at that moment. It can therefore end at once because no check is reported
    yet, with the previous commit's finished checks while the PR head still shows the previous
    commit, or before a slower workflow (`all-green`, `claude-review`, `codex-review`) has
    registered. In each case run it again after a short pause (a separate `sleep 15` call), up to a
    fixed bound (for example 2 minutes) while the result is not yet conclusive. If it is still
    inconclusive within the bound, the workflow did not trigger: stop and report instead of waiting
    forever.
3. When the command has finished, confirm that the result is the pushed commit's: the output of
    `gh pr view <n> --json headRefOid --jq .headRefOid` equals that of `git rev-parse HEAD`, run as two separate commands. Then confirm the
    `all-green` row of the output is present and finished; where the repository has none, confirm
    the checks it requires. A missing `all-green` row means a slower workflow has not registered:
    return to step 2. Do not use `--required`: it does not see a ruleset's required check.
4. On failure, identify the failing check in the same output and read its log with
    `gh run view <run-id> --log-failed`; the run id is in the check's link
    (`.../actions/runs/<run-id>/...`).
5. Classify the cause:
    - Review check (`claude-review`, `codex-review`) that failed because it raised findings: handle
        it under [Review on GitHub](#review-on-github), not here.
    - `all-green`: an aggregate of the other checks; classify its failure by the underlying checks.
    - Code-caused (test, lint, format, type check, Nix build or check): fix it, run the same check
        locally, push, and return to step 1.
    - External (AI review usage limit, GitHub or runner outage, network): do not change the work.
        If a retry can help, run `gh-gw run rerun-failed --repo <repo> --run-id <run-id>` once and return to step 1; if the
        check fails again or a retry cannot help, stop and report the check name and reason.
    - Undetermined: do not guess a fix; stop and report the check name and reason.
6. Stop and report when the same check still fails after three fix attempts.

`gh` reads public repositories only. In a private repository, run
`gh-gw pr read --repo <repo> --number <n> --include checks` where these steps run `gh pr checks` or
`gh pr view`, and `gh-gw run logs --repo <repo> --run-id <run-id>` where they run `gh run view`. With no
watcher there, run it again after a separate `sleep 60` call until the checks finish, within the
bound of step 2 per check.

A lane ends such a report with `LANE-BLOCKED: <reason>`; other sessions report to the user.

## Review on GitHub

In a repository that has them, as furedea/agent-config does, every PR is reviewed on GitHub by
`claude-review` and `codex-review`, both part of `all-green`; do not run a local code review there.
Elsewhere, wait for that repository's required checks and follow its own review process. The
mechanism is in the
[reusable-workflows README](https://github.com/furedea/reusable-workflows#readme).

1. After pushing, [wait for CI](#wait-for-ci) until every check has finished; failures that are review findings are
    handled by the following steps.
2. Read the findings: Claude's inline comments and summary comment, and Codex's inline comments and
    Codex Review Summary (`codex-review-state`), with
    `gh api repos/<owner>/<repo>/pulls/<n>/comments --paginate` (the path comes right after
    `gh api`, or the command asks for confirmation) and `gh pr view <n> --comments`, or in a private
    repository with `gh-gw pr read --repo <repo> --number <n> --include reviews,review-comments`.
3. Fix every finding of any severity within the task's scope, then push; the push re-runs both
    reviews. Do not defer a finding to the user. When the brief or Issue plan states a scope and
    threat model, a P2 or P3 finding outside it is not fixed: answer it as in step 5, citing that scope.
    Never answer a P0 or P1 finding as out of scope: fix it, or when a fix is impossible report it
    as open with `LANE-BLOCKED`. Correctness defects within the scope are still fixed.
4. A security finding must name a path by which input from an external entry point (a CLI
    argument, a socket request, a webhook, a file or repository content the program reads) reaches
    the flaw. When it names none, look for one yourself in the code: if you find one, the finding
    is real and step 3 applies. If you find none, the finding is advisory: do not change the work
    for it, and answer it in its thread with the entry points you checked. Resolve a P2 or P3
    advisory finding as in step 5; leave a P0 or P1 one open and report it as in step 6, so that
    the user, not the author of the code, decides.
5. Do not change the work for a finding that repeats on the same grounds, is a matter of taste, or
    is refuted with evidence. Answer it in its thread with `gh-gw review-thread reply`, resolve the
    thread with `gh-gw review-thread resolve` (`codex-review` fails while one is open), and record it
    in the PR body with the reason. Do not resolve a repeated P0 or P1 finding; it goes to step 6.
6. Stop and report the open findings instead of looping when a P0 or P1 finding repeats, when an
    area keeps failing, or after the third re-review that still raises new findings.

## Local Verification Before Delivery

1. Do not run `verification_session.py verify` or `status`; the sandbox protects the verification records, so recording
    verification stays with Stop, the pre-commit hooks, and CI.
2. Run the relevant tests directly when you need evidence for a decision.
3. Let the existing pre-commit hooks run normally at commit time.
4. Refresh necessary evidence if formatting, fixes, rebase, or other changes alter inputs after a direct test run.
5. After PR creation, check CI and [review on GitHub](#review-on-github) and proceed only to the authorized stage.

Stop does not necessarily run before commit, push, or merge, so pre-commit and CI are the delivery gates. For
conditions requiring manual checks, follow [TSDD Automatic Verification](../../tsdd/SKILL.md#automatic-verification).
