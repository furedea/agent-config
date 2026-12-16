# CI Handling

After every push, wait for the PR's checks before handling review findings or reporting.
A repository with no PR CI workflow has nothing to wait for here; a missing run in such a repository is not a failure.

1. Wait for the PR's checks with the single command `gh pr checks <n> --watch`, with no loop, command substitution, or `sleep` around it: such a wrapper makes the command guard ask. An interactive session runs it as one blocking background command and takes its completion notification. A delegated lane runs it in the foreground (Bash timeout at its maximum, 600000 ms) and re-runs the same command until the checks finish: ending the turn while CI runs makes the lane look `done` to its parent. Do not poll: one blocking command is fine; repeated manual checks across turns are not.
2. The checks register shortly after the push, and the command watches only the checks registered so far for the PR head at that moment. It can therefore end at once because no check is reported yet, with the previous commit's finished checks while the PR head still shows the previous commit, or before a slower workflow (`all-green`, `claude-review`, `codex-review`) has registered. In each case run it again after a short pause (a separate `sleep 15` call), up to a fixed bound (for example 2 minutes) while the result is not yet conclusive. If it is still inconclusive within the bound, the workflow did not trigger: stop and report instead of waiting forever.
3. When the command has finished, confirm that the result is the pushed commit's: the output of `gh pr view <n> --json headRefOid --jq .headRefOid` equals that of `git rev-parse HEAD`, run as two separate commands. Then confirm the `all-green` row of the output is present and finished; where the repository has none, confirm the checks it requires. A missing `all-green` row means a slower workflow has not registered: return to step 2. Do not use `--required`: it does not see a ruleset's required check.
4. On failure, identify the failing check in the same output and read its log with `gh run view <run-id> --log-failed`; the run id is in the check's link (`.../actions/runs/<run-id>/...`).
5. Classify the cause:
    - Review check (`claude-review`, `codex-review`) that failed because it raised findings: handle it under [Review handling](review_handling.md), not here.
    - `all-green`: an aggregate of the other checks; classify its failure by the underlying checks.
    - Code-caused (test, lint, format, type check, Nix build or check): fix it, run the same check locally, push, and return to step 1.
    - External (AI review usage limit, GitHub or runner outage, network): do not change the work. If a retry can help, run `gh-gw run rerun-failed --repo <repo> --run-id <run-id>` once and return to step 1; if the check fails again or a retry cannot help, stop and report the check name and reason.
    - Undetermined: do not guess a fix; stop and report the check name and reason.
6. Stop and report when the same check still fails after three fix attempts.

In a private repository, run `gh-gw pr read --repo <repo> --number <n> --include checks` where these steps run `gh pr checks` or `gh pr view`, and `gh-gw run logs --repo <repo> --run-id <run-id>` where they run `gh run view`. With no watcher there, run it again after a separate `sleep 60` call until the checks finish, within the bound of step 2 per check.

A lane ends such a report with `LANE-BLOCKED: <reason>`; other sessions report to the user.
