---
name: github-actions-style
description: >
    Apply this user's conventions when creating, changing, or reviewing GitHub Actions workflows
    and composite actions.
---

# GitHub Actions Coding Conventions

## 1. Permissions — Whitelist Approach

Set workflow-level `permissions: {}` (deny-all; the default token grants more than most jobs
need), then grant each job only the scopes it uses, at the lowest level that suffices:

```yaml
permissions: {}

jobs:
    build:
        permissions:
            contents: read # checkout
            pull-requests: write # post comments
```

Common keys: `contents`, `issues`, `pull-requests`, `packages`, `id-token` (OIDC), `checks`,
`statuses`.

## 2. timeout-minutes

Set `timeout-minutes` on every job — typically 5–15 minutes for CI (e.g. `timeout-minutes: 10`).

## 3. Shell Settings

Set workflow- or job-level `defaults.run.shell: bash` so steps run as
`bash --noprofile --norc -eo pipefail`. The default `bash -e {0}` lacks `pipefail`, so a failed
command in a pipe (e.g. `cmd | grep`) can succeed silently. For debugging, put `set -x` at the
top of a `run:` block.

## 4. Concurrency

Declare workflow-level `concurrency` so a newer run on the same ref cancels stale ones; use
`cancel-in-progress: false` for deploy workflows that must run in order.

```yaml
concurrency:
    group: ${{ github.workflow }}-${{ github.ref }}
    cancel-in-progress: true
```

## 5. Cache Design

- Measure cold and warm runs before adding a cache. Prefer GitHub's backend; use an external one
    only when self-hosted runner locality and measured transfer time justify its credentials and
    cost.
- Put every compatibility boundary in the primary key. Use partial (`restore-keys`) matches only
    when the consumer validates and reconciles stale contents; otherwise require an exact match.
    Always keep a correct cache-miss fallback.
- Pull-request caches are scoped to their merge refs and are not reusable by the default branch
    or sibling pull requests.
- Default-branch cache contents are readable by pull requests: do not cache broad paths that may
    hold credentials. On an external shared backend, untrusted workflows must not write caches
    that privileged workflows later execute.

## 6. Workflow File Names

Kebab-case with the `.yml` extension (e.g. `release-please.yml`) — an exception to the general
underscore rule for file names.

## 7. Composite Actions

zizmor is not run on composite actions (`action.yml`). Pass `inputs.*` and other untrusted
context to a `run:` step through `env:`, never by interpolating `${{ }}` into the script.
