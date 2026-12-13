# Rust Testing

Use `tsdd` to decide when to add or reuse tests, which behavior to cover, and the appropriate
verification level. The conventions below govern Rust test tooling and structure.

- Use `cargo test` as the default test command.
- Write unit tests in the target source file or module with `#[cfg(test)] mod tests`.
- A rare test module that `clippy::tests_outside_test_module` reports, such as one under `#[cfg(all(unix, test))]`, uses `#[expect(clippy::tests_outside_test_module, reason = "...")]`.
- Use `tests/*.rs` for integration tests that exercise public APIs or CLI behavior.
- Integration tests compile as a separate crate and should use only public APIs.
- Use doc tests for public examples that should stay compilable.
- Use temporary directories for filesystem tests. Do not touch the real home directory.
- Snapshot generated artifacts only when exact output is part of the behavior.
- Keep snapshots small and focused.
- Prefer fake implementations behind traits over broad mocking libraries.
- Use table-driven tests for the same behavior across multiple inputs.
- Use async tests only when the project already has an async runtime requirement.

## Property-Based Testing

Use `proptest` when `tsdd` calls for a property; it belongs in the template's `dev-dependencies`.

- Write a property with the `proptest!` macro and strategies that generate only the input domain
    the requirement covers.
- Commit the `proptest-regressions/` files proptest writes for a failing case, so the case runs
    first in every later run.

## Mutation Testing

The template's Nix devShell provides `cargo-mutants` (27.x). In a project created before that, add
`cargo-mutants` to the devShell first, then run it.

- Scope a run to the lines a branch changed:
    `git diff origin/main > "$TMPDIR/branch.diff"`, then `cargo mutants --in-diff "$TMPDIR/branch.diff"`.
- Scope a run to the changed file with `cargo mutants --file <path>`; repeat `--file` for more files.
- `cargo mutants --list` lists the mutants without building or testing them.
- Read survivors in `mutants.out/missed.txt`; `caught.txt`, `timeout.txt`, and `unviable.txt` list
    the other outcomes.
- Keep `mutants.out/` out of version control.

## Formal Verification

- Use Kani for bounded model checking on Rust code when assertions, panics, overflow, or
    unsafe-code invariants must hold over executions explored to a bound; a proof covers only
    that bound, so it suits high-risk code where a bounded counterexample search beats tests.
- Use Verus for deductive verification when an invariant must hold unbounded, for all inputs,
    on a pure core; reserve its annotation cost for cases where a bounded check or Tier 2
    tests cannot carry the risk (see [Verification tiers](../../tsdd/references/verification_tiers.md)).

## Test Structure

- **Unit test**: place next to the implementation in the same file or module.
- **Integration test**: place under `tests/` when testing public API, CLI behavior, or crate-level wiring.
- **Helper function**: prefer local helper functions when setup is lightweight or argument-driven.
- **Shared fixture**: keep it in the test module first; move to `tests/common/` only when multiple integration test files need it.
- **Fake implementation**: prefer explicit fake types over global mocks.
- **Parameterized cases**: use a table of cases and loop over it when one behavior has many inputs.

Example unit test layout:

```rust
pub fn normalize_name(input: &str) -> String {
    input.trim().replace('_', "-")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn normalize_name_trims_whitespace_and_replaces_underscores() {
        assert_eq!(normalize_name(" rust_style "), "rust-style");
    }
}
```
