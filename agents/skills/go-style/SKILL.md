---
name: go-style
description: >
    User-specific conventions for designing, writing, testing, and reviewing code in existing
    Go projects. Initial project scaffolding belongs to development-cycle.
---

# Go Coding Style Guidelines

## Scope

Code inside an already-bootstrapped Go project, once its Go toolchain and dependencies are usable:
package layout, types, errors, concurrency, tests, refactoring, review, naming. Project
initialization and Nix environment setup belong to `development-cycle`; routine Go edits do not
authorize introducing Nix or changing GitHub settings — preserve the existing environment workflow.

## References

Read only those relevant to the task; for a focused review, those for the affected concepts.

| Task                                                       | Read                                         |
| ---------------------------------------------------------- | -------------------------------------------- |
| Dependencies, package layout, tool commands, or lint gates | [Project tooling](references/tooling.md)     |
| Types, constructors, enums, sum types, or interfaces       | [Types](references/types.md)                 |
| Fallible operations, wrapping, sentinel errors, or panics  | [Error handling](references/errors.md)       |
| Writing, running, or reviewing tests                       | [Testing](references/testing.md)             |
| Contexts, goroutines, channels, or locks                   | [Concurrency](references/concurrency.md)     |
| Naming, formatting, doc comments, or logging               | [Code conventions](references/code_style.md) |
