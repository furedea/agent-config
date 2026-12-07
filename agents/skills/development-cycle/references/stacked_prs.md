# Stacked Pull Requests

Use this reference only when the user explicitly asks for a stacked pull request or a red-green
bug fix. Do not decide on your own that a bug deserves a stack; an ordinary fix request keeps the
test and the implementation in one commit and one pull request.

## Red-Green Bug Fix

A red-green stack records the Red observation from `tsdd` as CI evidence that outlives review.

| Layer | Branch           | Contents                                                  | Green CI means                     |
| ----- | ---------------- | --------------------------------------------------------- | ---------------------------------- |
| 1     | `test/<subject>` | The reproduction test only, marked as an expected failure | The test fails on the current code |
| 2     | `fix/<subject>`  | The fix and the removal of the expected-failure marker    | The same test passes with the fix  |

Expected-failure markers: pytest `@pytest.mark.xfail(strict=True, reason=...)`, Vitest
`test.fails`, Jest `test.failing`, Playwright `test.fail()`. The marker and its comment follow the
relevant `*-style` skill. Rust, Go, and Bats have no strict marker; do not use a stack for them.

Green on layer 1 proves only that the test fails, not why. Confirm the failure reason locally
before publishing, as `tsdd` requires for Red.

## Workflow

1. Start on an up-to-date default branch with a clean working tree, then run `git fetch origin`.
2. `gh stack init test/<subject>` creates layer 1 from the default branch and checks it out.
3. Add the reproduction test with its marker and comment. Commit as
    `test(<scope>): <subject written from the specification's perspective>`.
4. `gh stack add fix/<subject>` creates layer 2 on top of layer 1 and checks it out.
5. Remove the marker and its comment, implement the fix, and commit as `fix(<scope>): ...`.
6. Publish through the [GitHub Gateway](delivery.md#github-gateway): push each layer with
    `gh-gw git push --repo <owner>/<name> --branch <branch>`, then open layer 1 against the default
    branch and layer 2 against `test/<subject>` with `gh-gw pr create --draft`, each with a
    [pull request body](delivery.md#pull-request-body). Mark both ready with `gh-gw pr edit --ready`.
7. Report the stack with `gh stack view --short`.

Rules:

- Both layers share the same kebab-case `<subject>`.
- `gh stack init` without a branch name is interactive; do not use it. `gh stack submit`, `push`,
    and `sync` push with the agent's `gh` token, which cannot write, so the command guard denies them.
- Push follow-up commits to a layer with `gh-gw git push`. When a lower layer changes,
    `gh stack rebase` rebases the layers above it; publish each with `gh-gw git push`, which leases
    on the remote-tracking ref as [Delivery](delivery.md) describes, and stop and ask the user if the
    Gateway refuses with `lease_mismatch`.
- Merging is the user's: `gh stack merge` and the GitHub "Merge stack" button merge the whole stack
    all-or-nothing, and no agent command merges.
