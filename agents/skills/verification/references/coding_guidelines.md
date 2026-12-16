# Coding Guidelines

Existing project style takes precedence over these rules.

- Keep files focused: high-level code before lower-level details, and related concepts close together.
- Before writing new code, check whether related existing code, the standard library, platform features, or already-installed dependencies satisfy the requirement.
- Keep classes and modules single-purpose, cohesive, loosely coupled, and minimally public.
- Name classes by responsibility; order methods public-to-private; use DTOs at component boundaries.
- Keep domain-specific enums and exception classes near their owning class; use one exception class per domain failure concept unless it is shared across modules.
- Treat argument, nesting, and complexity limits as design signals: split responsibilities, drop derivable arguments, or move logic to the object that owns the data.
- Name one concept with one term; let name length match scope size; include units, trust/safety attributes, and boolean prefixes where they clarify meaning.
- Prefer DRY and YAGNI. Do not add features, abstractions, configuration, or dependencies the current request does not require.
- Separate policy from details; delay database, framework, and external-service decisions behind abstractions when doing so reduces coupling.
- Prefer Value Objects over raw primitives for values with validation, invariants, or domain behavior; use classification objects/enums when categories or state transitions have domain rules.
- Parse raw input into constrained types once at the boundary; do not re-validate the same value downstream.
- Make invalid states unrepresentable where the language allows: return expected failures as values (Result or an equivalent) and handle sum types exhaustively. Types do not replace tests for business rules, ordering, side effects, or integration.
