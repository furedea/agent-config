---
name: typescript-style
description: >
    User-specific conventions for designing, writing, testing, and reviewing code in existing
    TypeScript projects. Initial project scaffolding belongs to development-cycle.
---

# TypeScript Coding Style Guidelines

## Scope

For code in an already-bootstrapped TypeScript project: types, error handling, tests,
refactoring, review, naming, and imports. Initialization and Nix setup belong to
`development-cycle` — apply these conventions once the selected Node/pnpm environment and
dependencies are usable; routine edits must not introduce Nix, change GitHub settings, or
override the existing environment workflow.

## Task-Specific References

| Task                                               | Read                                         |
| -------------------------------------------------- | -------------------------------------------- |
| Dependencies, layout, tool commands, type checking | [Project tooling](references/tooling.md)     |
| Unions, value objects, immutability, input parsing | [Types](references/types.md)                 |
| Expected failures, throwing, promises              | [Error handling](references/errors.md)       |
| Tests                                              | [Testing](references/testing.md)             |
| File naming, comments, user-facing wording         | [Code conventions](references/code_style.md) |

Read only the references relevant to the task.
