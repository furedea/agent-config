# Rust Project Tooling

## Package Management

- Use Cargo for package operations. Add dependencies with `cargo add <crate>` and
    development dependencies with `cargo add --dev <crate>` when `cargo add` is available.
- Use `cargo check` for a fast compile/type-check pass when tests are not needed yet.
- Do not edit `Cargo.lock` manually. Commit `Cargo.lock` for applications, CLI tools, and
    internal tools; for library crates, follow the repository's existing `Cargo.lock` policy.
- Do not use `@latest`-style version shortcuts in documentation or committed commands.
- Do not add a dependency only because it is common: add it when it removes real boundary
    complexity or prevents error-prone code.

## Directory Structure

- Follow Cargo's standard layout: production code in `src/`, integration tests in `tests/`,
    `examples/` only for runnable examples that should compile, and unit tests near the module
    when they need private access.
- Keep `src/main.rs` thin for binary crates: parse CLI arguments and call library code. Put
    reusable execution logic in `src/lib.rs` and focused modules under `src/`.
- Use `mod.rs` only when the existing project already uses that style; otherwise add the new
    module as a sibling `src/<name>.rs`, never `src/<name>/mod.rs`.

## File Standards

- Let `rustfmt` define formatting; do not hand-format around it.
- Put one top-level concept per file when the concept has real behavior.
- Keep generated code out of hand-written modules unless the project has a clear
    generated-code convention.

## Quality Gates

Confirm the relevant verification results before finishing Rust changes. Follow `tsdd`'s
Automatic Verification policy for execution needs and reuse of successful hook evidence. The
default commands are below; use the project's stricter gate when defined:

```bash
cargo fmt --check
cargo clippy --all-targets -- -D warnings
cargo test
```

- `clippy::allow_attributes_without_reason` requires a `reason` on every `#[allow]` and
    `#[expect]`; `clippy::allow_attributes` prefers `#[expect]`.
- Allow a lint in `Cargo.toml` only with a comment that gives the reason. A crate-wide
    `Cargo.toml` allow needs the user's approval, the same as a per-site suppression.

A project not created from template-rust has no lint table, so these lints default to allow.
Add the package-level guard:

```toml
[lints.rust]
unsafe_code = "forbid"

[lints.clippy]
pedantic = { level = "warn", priority = -1 }
dbg_macro = "deny"
todo = "deny"
unimplemented = "deny"
```
