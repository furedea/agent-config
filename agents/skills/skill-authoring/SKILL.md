---
name: skill-authoring
description: >
    Use when authoring, revising, evaluating, or compressing an agent skill, whether shared or
    repository-local. Not for ordinary coding or general documentation.
---

# Skill Authoring

## Scope

This skill governs how agent skills are designed, evaluated, and trimmed: frontmatter triggering,
prose-versus-mechanism placement, and length.

Out of scope and delegated elsewhere:

- Where durable information belongs in a repository → the `source-of-truth` skill.
- Code and test methodology → the `tsdd` skill.
- Architecture decision records → the `adr` skill.
- Git delivery (branches, commits, pull requests) → the `development-cycle` skill.

## Design and Optimization Rules

1. **Earliest sufficient tier (ADR-0023).** Do not carry a rule in a skill (Tier 6) when a static
    check, type, test, hook, CI gate, or automated review (Tiers 1–5) can enforce it. Once an
    earlier tier covers a rule, delete the prose.
2. **Verification-driven optimization.** Make verifiable parts verifiable before trimming:
    frontmatter triggering via a Trigger Eval measuring both Recall and Precision, and behavioral
    rules via deterministic evals (no LLM judge). Trim length only while confirming accuracy and
    trigger quality do not regress.
3. **Unverifiable guidance.** Keep a rule no tier can verify only when it is a concrete brake on a
    real agent failure mode, as one concise sentence; omit textbook definitions, abstract advice,
    and cross-section repetition. When proposing edits or deletions touching such lines, show the
    before/after wording with measured eval data and get explicit human approval.
4. **SSOT and progressive disclosure.** Do not duplicate a skill's delegation lists or prose rules
    in hardcoded tests. Keep `SKILL.md` minimal; put on-demand details, tables, and rare procedures
    under `references/`.
