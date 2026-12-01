---
status: accepted
date: 2026-12-01
supersedes: [ADR-0031]
related: [ADR-0013]
---

# Declare every write-protected path and trust a protected gh configuration

## Context and Problem Statement

The host mints the agent GitHub token into `~/.config/agent-harness/gh` and points `GH_CONFIG_DIR` there
([ADR-0031](0031_own_the_harness_protection_and_agent_github_policy_in_the_source.md),
[dotfiles#532](https://github.com/furedea/dotfiles/pull/532)). Sandboxed commands could not write it, but Claude's
file tools and the providers that rely only on `guard_file.py harness` could: an agent that wrote `config.yml` there
could add a gh alias or an `http_unix_socket`, neither of which the gh guard sees in the command text. Because any
other command on a line might write that configuration after the hook read it, the guard also asked for every gh read
that shared its line with such a command, even with a literal `--repo`
([#282](https://github.com/furedea/agent-config/issues/282)), which stalled lanes on lines such as
`git fetch && gh pr view 12 --repo o/r`. How should the directory be declared unwritable, and may the guard rely on
that declaration?

## Considered Options

- One declaration of every path agents must not write, `agents/hooks/rules/write_protected_paths.json`, each with a
    purpose, which the provider settings, `guard_file.py harness`, and the gh guard all read
- A sibling declaration for the gh configuration beside `harness_roots.json`
- Keep the declaration as is and let the gh guard keep asking until the GitHub Gateway
    ([#181](https://github.com/furedea/agent-config/issues/181)) removes the token from agents

## Decision Outcome

Chosen option: "One declaration of every path agents must not write", because the provider settings, the file
guard, and the gh guard need the same answer to one question, whether an agent can write a path, and a second file
would make each of them read two lists that tests must keep aligned. The purpose keeps the refusal accurate: a harness
root changes in this source, the gh configuration on the host.

- The gh guard runs a read that names its repository with a literal `--repo` beside another command, for a
    provider whose sandbox keeps shell commands out of the gh configuration (Claude and Codex), when
    `GH_CONFIG_DIR` is absolute, exists, and its real location, and that of each `config.yml` and `hosts.yml` in it, lies inside
    a path declared with the `gh-config` purpose as written; a harness root does not count, because only the gh
    configuration is denied to sandboxed commands of every provider. Everything else gh reads for such a call comes from variables, which the line can
    change only by an assignment that still asks; `_read_host_problem` lists the vectors and
    `tests/hooks/test_gh_protected_config.py` holds them.
- The guard cannot test writability itself, since the hook runs as the user. It trusts the declaration because
    `tests/test_harness_protection.py` checks it against every provider's settings, and the gh configuration is also
    in Claude's `denyWrite` and read-only in Codex's `guarded` profile, since a working or temporary directory inside
    it would otherwise stay writable.

### Consequences

- Good, because file tools of every provider now refuse the gh configuration, and the declaration says why.
- Good, because joined lines with a literal `--repo` no longer wait for approval in Claude and Codex on a host
    that supplies `GH_CONFIG_DIR`.
- Bad, because Antigravity and the hook-only providers keep asking: the file guard covers only their file tools,
    and no sandbox rule here keeps their shells out of the gh configuration.
- Bad, because the guard's allowance rests on the provider settings being installed as declared; a host that renders
    older settings, or a provider whose sandbox ignores `denyWrite`, loses the guarantee without the guard noticing.
- Bad, because a host without `GH_CONFIG_DIR` keeps asking, as before, since gh then reads `~/.config/gh`, which no
    declaration covers.
