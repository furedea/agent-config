# Contributing

## Check a Local Change

Render the working tree and verify the rendered output, as the `render` job in CI does. Use the
`agent-harness` revision locked in `flake.lock`, not whichever one is first on `PATH`: an older
release may not match this source. CI installs that revision with
[`install-agent-harness`](.github/actions/install-agent-harness/action.yml); where the flake does
not publish the package (it does so for macOS only), install it the same way, then run everything
inside `nix develop` so the locked binary and the declared tools are the ones used:

```sh
prefix="$(mktemp -d)"
nix develop --command agent-harness install --source agents --prefix "$prefix"
nix develop --command agent-harness verify --source agents --prefix "$prefix"
nix develop --command uv run pytest
nix develop --command bats tests/bootstrap_server.bats
```

Work flows through Issues, task worktrees, and reviewed pull requests; see
[`docs/DESIGN.md`](docs/DESIGN.md). Commit messages follow Conventional Commits. Record a decision
that is not obvious from the code as an ADR under [`docs/adr/`](docs/adr/).

## Check This Machine

Tests that check what is installed on the machine, such as the installed T3 Code against
[`agents/t3_tools.json`](agents/t3_tools.json), carry the `host` marker and live in
[`tests/host/`](tests/host/); collection stops when the two disagree. They skip where the program
they check is absent, as in CI. Run them from a pinned source, without uv or the dev shell, with
the flake's `host-tests` package; extra arguments go to pytest:

```sh
nix run github:furedea/agent-config/<revision>#host-tests
```

harness-doctor in `furedea/dotfiles` runs `${agent-config.packages.${system}.host-tests}/bin/host-tests`
weekly and counts a failure or a skip as NG. Keep tests in `tests/host/` to the standard library
and pytest, the only package its interpreter carries.

## Releases

release-please derives the version from Conventional Commits. The version stays below 1.0.0 until
the architecture in #181 is complete; 1.0.0 is released together with it. Until then:

| Commit                   | Bump  | Meaning for consumers                                                                                                                           |
| ------------------------ | ----- | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| `feat`                   | minor | Agent behavior changes: new or changed rules, hooks, or skills.                                                                                 |
| `fix`                    | patch | Fixes to existing behavior.                                                                                                                     |
| breaking (`!` or footer) | minor | Consumers must change something: paths, settings schema, or removed or renamed skills or hooks. Listed under BREAKING CHANGES in the changelog. |
