# Rust Testing

Use `verification` to decide when to add or reuse tests, which behavior to cover, and the appropriate
verification level. The conventions below govern Rust test tooling and structure.

- Use `cargo test` as the default test command.
- Unit tests: in the target source file or module with `#[cfg(test)] mod tests`. A rare test
    module that `clippy::tests_outside_test_module` reports, such as one under
    `#[cfg(all(unix, test))]`, uses
    `#[expect(clippy::tests_outside_test_module, reason = "...")]`.
- Integration tests: `tests/*.rs` for public APIs, CLI behavior, or crate-level wiring;
    they compile as a separate crate and should use only public APIs. Use doc tests for public
    examples that should stay compilable.
- Filesystem tests: temporary directories only; never touch the real home directory.
- Snapshots: only when exact output is part of the behavior; keep them small and focused.
- Fakes: explicit fake types behind traits, passed in — not broad mocking libraries or global
    mocks. The ast-grep rule `rs_no_mocking_library` bans mocking crates such as `mockall`
    (`#[automock]`, `mockall::mock!`); write a small fake struct instead.
- Parameterized cases: a table of cases looped over when one behavior has many inputs.
- Helpers and fixtures: local helper functions for lightweight or argument-driven setup; keep
    shared fixtures in the test module first, moving them to `tests/common/` only when multiple
    integration test files need them.
- Use async tests only when the project already has an async runtime requirement.

## Property-Based Testing

Use `proptest` when `verification` calls for a property; it belongs in the template's
`dev-dependencies`.

- Write a property with the `proptest!` macro and strategies that generate only the input
    domain the requirement covers.
- Commit the `proptest-regressions/` files proptest writes for a failing case, so the case
    runs first in every later run.

## Mutation Testing

The template's Nix devShell provides `cargo-mutants` (27.x). In a project created before that,
add `cargo-mutants` to the devShell first, then run it.

- Scope a run to the lines a branch changed:
    `git diff origin/main > "$TMPDIR/branch.diff"`, then
    `cargo mutants --in-diff "$TMPDIR/branch.diff"`.
- Scope a run to the changed file with `cargo mutants --file <path>`; repeat `--file` for
    more files.
- `cargo mutants --list` lists the mutants without building or testing them.
- Read survivors in `mutants.out/missed.txt`; `caught.txt`, `timeout.txt`, and
    `unviable.txt` list the other outcomes.
- Keep `mutants.out/` out of version control.

## Formal Verification

- Use Kani for bounded model checking when assertions, panics, overflow, or unsafe-code
    invariants must hold over executions explored to a bound; a proof covers only that bound,
    so it suits high-risk code where a bounded counterexample search beats tests (see
    [Verification tiers](../../verification/references/verification_tiers.md) for tier selection).
