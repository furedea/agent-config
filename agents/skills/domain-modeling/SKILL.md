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

Present confirmed facts, agreed definitions, and rules in a separate section before proposals,
assumptions, and open questions; stop once the model suffices for the requested decision.

Clarifying concepts authorizes no implementation, bulk renaming, public API change, or unrequested
document edits, and requires no class, Entity, or Value Object per concept.

Reuse existing authoritative material; do not automatically create `CONTEXT.md` or a context map
when the first term is clarified. Add a glossary only when the code cannot convey the distinctions
to every relevant audience.

Record a significant design choice with `adr` and accepted observable contracts with `verification`; a
scenario becomes an acceptance criterion only when the requirement source grounds it.
