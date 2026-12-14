---
name: python-style
description: >
    User-specific conventions for designing, writing, testing, and reviewing code in existing
    Python projects. Initial project scaffolding belongs to development-cycle.
---

# Python Coding Style Guidelines

## Scope

Apply to code in an already-bootstrapped Python project — class design, test authoring, refactoring,
code review, naming, imports, docstrings — once its selected environment and dependencies are usable.
Project initialization and Nix setup belong to `development-cycle`; routine edits authorize no Nix or
GitHub settings changes — preserve the existing environment workflow.

## Task-Specific References

| Task                                                           | Read                                            |
| -------------------------------------------------------------- | ----------------------------------------------- |
| Dependencies, source layout, tool commands, or type checking   | [Project tooling](references/tooling.md)        |
| Classes, Value Objects, enums, or construction boundaries      | [Models and construction](references/models.md) |
| Writing, running, or reviewing tests                           | [Testing](references/testing.md)                |
| Functions, naming, imports, formatting, logging, or docstrings | [Code conventions](references/code_style.md)    |

Read only the reference(s) for the affected concepts, including in a focused review.
