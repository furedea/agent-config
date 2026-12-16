# Repository Creation and Configuration

Use this reference for requested GitHub repository creation or application of the user's standard repository policy. It does not require Nix environment setup; repository configuration, repository creation, and development environment setup are separate tasks chosen only as the request needs. Preserve existing source, manifests, lockfiles, CI, hooks, and project conventions; a template is not an instruction to overwrite a repo. Inspect the chosen template or existing project for actual versions and provided files, preserve checked-in locks, and report partial completion and blockers without expanding into unrelated repositories, global configuration, or publication.

Do not introduce Nix or change GitHub settings merely because a code-editing task loads a language skill. Machine-wide package and system configuration is outside this skill.

## Command Ownership

`repo` is a command of the user's dotfiles, not part of this source. Its behavior is defined by the dotfiles checkout's `github/repo.py`, and the policy payloads are `github/repo_settings.json` and `github/ruleset.json`; inspect these instead of reproducing their settings here. Use `repo create --help` or `repo configure --help` for current arguments.

If `repo` is unavailable, stop and ask the user to provide it. Do not search for the dotfiles checkout, run its entry point directly, or replace it with a workflow that skips the standard configuration.

## New GitHub Repository

1. Establish the target owner/name, visibility, and language. Resolve missing choices that affect publication or licensing, default to private visibility, and ask only for what the requirements cannot decide. Inspect any license inherited from a template as well as explicit creation options.
2. Use `repo create <owner/name> <visibility> --lang <python|typescript|rust|go|tex|minimal>` for a supported language (use `minimal` for languages without a dedicated option), or omit `--lang` when a bare repository is intended. `repo` owns the mapping from language to template. Supply exactly one supported visibility option; the command owns the ghq clone destination, so do not add `--clone` or `--source`.
3. Check the exit status before using the printed destination. Do not use `cd "$(repo create ...)"` as a success guard: the outer command can still execute when creation fails.
4. Inspect the clone and local adjustments. The command applies supported manifest-name changes and standard GitHub configuration. It installs Lefthook only when its configuration and the executable are available; check the outcome instead of assuming installation occurred.
5. Continue to environment setup only when requested. Template renames may leave local changes; commit and publication are governed by [Commits](commits.md) and [Pull requests](pull_request.md), not by creation success.

Creation and configuration are not atomic. If a later stage fails, inspect the remote and clone before retrying. Report completed stages; do not delete the remote or local files to restart.

## Existing GitHub Repository

Use `repo configure <owner/name>` when applying the full standard repository policy is requested. Resolve the exact target from the request or verified remote; prefer an explicit owner/name over the authenticated-user default when working with an existing repository.

This command applies all of the following:

- Repository settings from `github/repo_settings.json`.
- Vulnerability alerts and the dependency graph.
- The common ruleset from `github/ruleset.json`, updating a same-named ruleset or creating it.
- CodeQL default setup for public repositories; private and already configured ones are skipped. It takes over from any advanced CodeQL workflow, and a failure only warns, so verify its state.
- Immutable releases for every repository, public or private. Only releases published afterwards are locked (tag and assets); earlier releases stay mutable, and a failure only warns.

Inspect the current policy payloads and relevant remote state before applying them, including whether the ruleset's branch target and required checks fit the repository. The command is not a ruleset-only operation and does not create the CI workflows needed to satisfy required checks. If the request covers only rulesets or conflicts with existing policy, explain the mismatch and resolve the intended scope before applying the broader command. An explicit request for the full standard policy does not need repeated authorization for each included step.

Verify the resulting settings through read-only GitHub queries where available. If application or verification fails, report partial results and remaining work; do not claim the whole policy was applied. No clone, Nix activation, or source edit is required for configuration alone.
