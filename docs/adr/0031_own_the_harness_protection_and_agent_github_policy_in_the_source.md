---
status: accepted
date: 2026-11-29
supersedes: [ADR-0013]
related: [ADR-0008, ADR-0011]
partly-superseded-by: [ADR-0032]
amended:
  - "2026-12-01: the harness roots moved into write_protected_paths.json beside the agent gh configuration, which the gh guard trusts (ADR-0032)"
---

# Own the harness protection and the agent GitHub policy in the source

## Context and Problem Statement

agent-harness now only renders and installs a source
([agent-harness#262](https://github.com/furedea/agent-harness/issues/262)). It no longer denies writes to the files it
installs, no longer writes the `protected_paths.json` list that `guard_file.py` read, and no longer composes the agent
GitHub token wiring (`GH_CONFIG_DIR`, the GitHub hosts, the `gh *` exclusion, the App key denial) into the settings.
Without a replacement, upgrading agent-harness would silently let agents edit their own hooks and settings, make the
harness guard refuse every edit for want of its list, and send `gh` out of the sandbox with the user's own login.
Where do these rules live now, and in what form?

## Considered Options

- One declared root per harness (`agents/hooks/rules/harness_roots.json`), mirrored in each provider's native
    settings, plus the GitHub policy in the source settings with `GH_CONFIG_DIR` supplied by the host
- Copy the per-file list the old harness generated into the source settings and the hook
- Keep the GitHub policy on the host, as ADR-0013 decided, and only move the protection

## Decision Outcome

Chosen option: "One declared root per harness, the GitHub policy in the source, `GH_CONFIG_DIR` from the host",
because a root covers every file the harness installs there now or later, so the list changes only when a harness is
added, while a per-file list goes stale with every new hook. The host keeps the part that differs per host: the path of
the token directory, which neither Claude Code's `env` nor Codex's `shell_environment_policy` expands from `~`, and the
minting of the token from a key only some hosts hold.

- File tools are denied each root natively (Claude `Edit(...)`, Antigravity `write_file(...)`) and by
    `guard_file.py harness`, which reads the same declaration for every provider, including those without native rules.
- Sandboxed commands cannot write a root because both sandboxes write only an allowlist: Claude's `allowWrite` and the
    working directory, and Codex's `guarded` profile, which mirrors that list. Tests keep the lists out of every root.
- `gh` runs inside the Claude sandbox, which reaches `github.com` and `api.github.com`. The App key stays unreadable
    through the secret path policy (`~/.ssh/**`, `**/*.pem`), so the source names no key file.

### Consequences

- Good, because protection, token use, and isolation are declared once here and verified by tests against the
    declaration, whatever agent-harness revision renders them.
- Good, because the source carries no host path or key name.
- Bad, because file tools can no longer write anything under a root, including Claude Code's plan files in
    `~/.claude/plans` and `~/.claude/keybindings.json`; the user edits those directly.
- Bad, because sandboxed commands can send anything they read to GitHub with the readable App token, as they could
    when the harness composed the same wiring; the App's repository selection and permissions bound what that token
    can reach, so the host keeps them narrow.
- Bad, because a host without an App key now also opens GitHub in the sandbox and runs `gh` there unauthenticated,
    instead of running `gh` outside the sandbox with the user's own login.
