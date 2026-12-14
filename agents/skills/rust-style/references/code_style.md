# Rust Code Conventions

## Logging and Diagnostics

- Short-lived CLI tools may use `eprintln!` for warnings and progress. Libraries must not
    initialize global logging.
- Use `tracing` only when the project needs structured logs, spans, or long-running
    diagnostics.
- Include paths, command names, and config keys in diagnostics when they explain the failure.

## Naming Conventions

### Module Naming

- Name modules for the domain or action they contain, without agent suffixes: `render.rs` not
    `renderer.rs`, `install.rs` not `installer.rs`, `config.rs` not `config_manager.rs`.
- Use `Renderer` or `Installer` as type names only when the type owns behavior.

## Imports

- Group imports as standard library, third-party crates, then local crate modules. Let rustfmt
    sort and format imports when the project enables that behavior.
- Avoid `as` aliases unless they remove ambiguity or follow a local convention. Prefer
    `crate::` for crate-local imports and `super::` for parent-module test imports. Keep trait
    imports close to the code that needs method resolution.

## Whitespace and Line Breaks

- Break long method chains at semantic boundaries. Keep one blank line between groups of
    related items when it improves scanning.

## Comments and Documentation

- Comments explain why, not what. Prefer clear types, function names, and module boundaries
    over explanatory comments.
- Include examples in doc comments only when they should compile as doc tests. Use `//!` for
    module-level documentation and `///` for item documentation.
- Architectural choices, dependency decisions, and external-tool boundary rules belong in
    ADRs. Do not write prose specifications that duplicate tests.
