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

## Tier 3: Bounded & automated formal verification

Applies when a decidable question needs every case, a witness, or interleavings tests cannot
reach, within a bound: direct SMT checks via `z3-solver` for rule or regex contradiction and
overlap and policy contradictions, model checking via Quint for concurrent or state-machine
designs before code, and bounded model checking of Rust production code via Kani (in other
languages, PBT + `z3-solver` instead). Unnecessary when Tier 1 or 2 already decides the
property, when explicit examples exhaust the domain, or when the model would only restate the
implementation.

## Tier 4: Unbounded mathematical proof

Applies when an invariant must hold unbounded, for all inputs, and a counterexample is too
costly to leave to testing: interactive theorem proving via Lean 4 over a design or
specification model — specification proofs plus a proved test oracle cross-checked against
production code via differential PBT, in the AWS Cedar style. Verifying production code
directly with a code-level deductive verifier is out of scope for normal repositories and is
considered only for OS-kernel or cryptographic-primitive class code, where zero
spec-to-code gap is required. Unnecessary for I/O-heavy or rapidly changing code, when a
bounded check or Tier 2 evidence carries the risk, or when the formalization cost exceeds the
failure cost.

The standard formal verification stack is four pillars — `z3-solver`, Quint, Kani, and Lean 4 —
split by what is verified and how far the proof reaches:

|                                  | Tier 3: Bounded & automated                                                                   | Tier 4: Unbounded mathematical proof                                                                                                                                  |
| -------------------------------- | --------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Design / specification model** | `z3-solver` (rule/regex contradiction and overlap); Quint (concurrent / state-machine design) | `Lean 4` (specification proofs + proved test oracle cross-checked against production code via differential PBT, AWS Cedar style)                                      |
| **Production code directly**     | `Kani` (Rust bounded model checking; other languages rely on PBT + `z3-solver`)               | Out of scope for normal repositories; code-level deductive verifiers only for OS-kernel or cryptographic-primitive class code where zero spec-to-code gap is required |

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
in [rust-style](../../rust-style/references/testing.md) and direct SMT via `z3-solver` in
[python-style](../../python-style/references/testing.md). Name Quint or Lean 4 invocations in
the project that adopts them, since they verify a design or specification rather than a
language idiom.
