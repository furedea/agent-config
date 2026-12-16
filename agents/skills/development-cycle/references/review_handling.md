# Review Handling

In a repository that has them, as furedea/agent-config does, every PR is reviewed on GitHub by
`claude-review` and `codex-review`, both part of `all-green`; do not run a local code review there.
Elsewhere, wait for that repository's required checks and follow its own review process. The
mechanism is in the
[reusable-workflows README](https://github.com/furedea/reusable-workflows#readme).

1. After pushing, [wait for CI](ci_handling.md) until every check has finished; failures that are review findings are handled by the following steps.
2. Read the findings: Claude's inline comments and summary comment, and Codex's inline comments and Codex Review Summary (`codex-review-state`), with `gh api repos/<owner>/<repo>/pulls/<n>/comments --paginate` (the path comes right after `gh api`, or the command asks for confirmation) and `gh pr view <n> --comments`, or in a private repository with `gh-gw pr read --repo <repo> --number <n> --include reviews,review-comments`.
3. Fix every finding of any severity within the task's scope, then push; the push re-runs both reviews. Do not defer a finding to the user. When the brief or Issue plan states a scope and threat model, a P2 or P3 finding outside it is not fixed: answer it as in step 5, citing that scope. Never answer a P0 or P1 finding as out of scope: fix it, or when a fix is impossible report it as open with `LANE-BLOCKED`. Correctness defects within the scope are still fixed.
4. A security finding must name a path by which input from an external entry point (a CLI argument, a socket request, a webhook, a file or repository content the program reads) reaches the flaw. When it names none, look for one yourself in the code: if you find one, the finding is real and step 3 applies. If you find none, the finding is advisory: do not change the work for it, and answer it in its thread with the entry points you checked. Resolve a P2 or P3 advisory finding as in step 5; leave a P0 or P1 one open and report it as in step 6, so that the user, not the author of the code, decides.
5. Do not change the work for a finding that repeats on the same grounds, is a matter of taste, or is refuted with evidence. Answer it in its thread with `gh-gw review-thread reply`, resolve the thread with `gh-gw review-thread resolve` (`codex-review` fails while one is open), and record it in the PR body with the reason. Do not resolve a repeated P0 or P1 finding; it goes to step 6.
6. Stop and report the open findings instead of looping when a P0 or P1 finding repeats, when an area keeps failing, or after the third re-review that still raises new findings.
