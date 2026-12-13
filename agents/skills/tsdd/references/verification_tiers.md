# Verification Tiers

Choose the earliest tier that can decide a property with the confidence its risk requires
([ADR-0023](../../../../docs/adr/0023_place_skill_responsibilities_at_the_earliest_sufficient_tier.md)).
Escalate only when the earlier tiers cannot decide it sufficiently, and stop once a tier does.
Hooks and CI are the mechanisms that run a tier, not a tier of their own. A proof or a passing
check proves the formalized property, not that the requirement source was read correctly, so
keep an independent oracle (see
[Test Oracles and Falsification](../SKILL.md#test-oracles-and-falsification)).

## Tier 1: Static analysis and types

Applies first, where available: formatting, lint, and type checks decide shape and many
invariants cheaply and deterministically. Insufficient for behavior, ordering, or anything
only execution or a proof can decide, so do not stop there when behavior is the risk.

## Tier 2: Dynamic tests

Applies to observable behavior, in this order: examples (unit and integration tests), then
property-based tests for an invariant over a domain, then scoped mutation testing on high-risk
changes — safety and permission decisions, parsers of untrusted input, policy evaluation —
never on every push or as a per-PR gate. Skip a layer when an earlier one already enforces
the guarantee (Tier 1) or exhaustively covers a small domain.

## Tier 3: Automated formal verification

Applies when a decidable question needs every case, a witness, or interleavings tests cannot
reach: direct SMT checks via `z3-solver` for rule or regex contradiction and overlap and
policy contradictions, and model checking via Quint for concurrent or state-machine designs
before code, or a language-specific bounded model checker on the code itself. Unnecessary
when Tier 1 or 2 already decides the property, when explicit examples exhaust the domain, or
when the model would only restate the implementation.

## Tier 4: Heavyweight formal verification

Applies when an invariant must hold unbounded, for all inputs, and a counterexample is too
costly to leave to testing: deductive verification via Dafny for a non-Rust pure core, or a
language-specific verifier for Rust, and interactive theorem proving via Lean 4 for complex
specifications or a proved test oracle. Unnecessary for I/O-heavy or rapidly changing code,
when a bounded check or Tier 2 evidence carries the risk, or when the formalization cost
exceeds the failure cost.

## Tier 5: Deterministic-path non-deterministic judgment

Applies to what no earlier tier can decide: requirement interpretation, architecture, and
novel risk. Prefer the deterministic path — a fixed-question judgement such as `jev-lint` —
over open-ended AI review, and use either only for the residual question. Unnecessary for
anything a machine can decide; do not ask a model to re-judge a lint, type, test, or proof
result.

## Tier 6: Non-deterministic guidance

Applies last, to constraints and choices no earlier tier can take: when to escalate, which
option fits, and handoffs between skills, carried as prose in `SKILL.md` and `AGENTS.md`.
Guidance is not evidence. When part of a cycle becomes fixed and checkable, move it to an
earlier tier and delete the prose (ADR-0023).

## Ownership

This reference chooses the tier; the language style skills name the tools. Property-based and
mutation tools already live there (`proptest` and `cargo-mutants` in `rust-style`,
Hypothesis and `mutmut` in `python-style`), as do the language-specific formal tools: Kani
and Verus in [rust-style](../../rust-style/references/testing.md) and direct SMT via
`z3-solver` in [python-style](../../python-style/references/testing.md). Name Quint, Dafny,
or Lean invocations in the project that adopts them, since they verify a design or core
rather than a language idiom.
