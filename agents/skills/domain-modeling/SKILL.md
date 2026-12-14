---
name: domain-modeling
description: >
    Clarify ambiguous domain terminology, concept boundaries, relationships, state transitions,
    and invariants during requirements or design work. Not needed merely to read existing terms
    or format documentation and ADRs.
---

# Domain Modeling

Use this when a material ambiguity appears, even during implementation; it is never mandatory.

## Clarify the Model

- Investigate code, requirements, and vocabulary first; keep the scope to the task.
- Separate overloaded terms, synonyms, and hidden concepts; propose precise domain terms.
- Fix the context each definition applies to: keep names consistent within a context, map legitimate
    differences across contexts, and take boundaries from domain meaning, not file layout.
- Use concrete scenarios to settle relationships, ownership, identity, lifecycle transitions, and
    invariants, exploring only distinctions that can change the task.
- Treat hypothetical scenarios as questions, not requirements, and surface conflicts between code
    and documents instead of silently choosing an interpretation.

## Outcomes and Boundaries

Report agreed definitions and rules, keeping what code or requirements confirm under one heading and
what remains an assumption or open question under another; stop once the model suffices.

Clarifying concepts authorizes no implementation, bulk renaming, public API change, or unrequested
document edits, and requires no class, Entity, or Value Object per concept.

Record a significant design choice with `adr` and accepted observable contracts with `tsdd`; a
scenario becomes an acceptance criterion only when the requirement source grounds it.
