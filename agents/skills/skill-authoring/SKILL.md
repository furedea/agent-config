---
name: skill-authoring
description: >
    Use when authoring, revising, evaluating, or compressing an agent skill or the AGENTS.md
    entry map, whether shared or repository-local. Not for ordinary coding or general documentation.
---

# Skill Authoring

## Scope

This skill governs how agent skills are designed, evaluated, and trimmed: frontmatter triggering,
prose-versus-mechanism placement, length, and the `AGENTS.md` entry map that points to them.

## Design and Optimization Rules

1. **Earliest sufficient tier (ADR-0023; [Verification tiers](../verification/references/verification_tiers.md)).**
    Prefer static analysis, types, tests, formal verification, proof, or fixed-question judgement to
    prose guidance (Tier 6); hooks and CI run those tiers. Once an earlier tier covers a rule, delete the prose.
2. **Verification-driven optimization.** Make verifiable parts verifiable before trimming: a
    Trigger Eval — positive, negative, and borderline prompts measuring skill-invocation Recall
    and Precision — for frontmatter triggering, and deterministic evals grading transcripts/outputs
    without an LLM judge for behavioral rules. Trim length only while confirming accuracy and
    trigger quality do not regress: change one hypothesis at a time, re-measure under the same
    conditions, and revert a change that worsens the score before the next iteration (`hillclimb`).
3. **Unverifiable guidance.** Keep a rule no tier can verify only when it is a concrete brake on a
    real agent failure mode, as one concise sentence; omit textbook definitions, abstract advice,
    and cross-section repetition. When proposing edits or deletions touching such lines, show the
    before/after wording with measured eval data and get explicit human approval.
4. **SSOT and progressive disclosure.** Do not duplicate a skill's delegation lists or prose rules
    in hardcoded tests. Keep `SKILL.md` minimal; put on-demand details, tables, and rare procedures
    under `references/`.
5. **`AGENTS.md` entry map.** Keep it a short navigation map — summary, constraints, and pointers —
    within its line limit. Do not duplicate requirements, implementation detail, ADR rationale, or
    anything already owned by code, schema, or `docs/`; link to it instead.
