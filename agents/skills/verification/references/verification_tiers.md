# Verification Tiers

Choose the earliest tier that can decide a property with the confidence its risk requires
([ADR-0023](../../../../docs/adr/0023_place_skill_responsibilities_at_the_earliest_sufficient_tier.md)). Escalate only
when earlier tiers cannot decide it, and stop once one does. Hooks and CI run a tier; they are not one. A proof proves
the formalized property, not that the requirement source was read correctly — keep an independent oracle (see [Test
Oracles and Falsification](../SKILL.md#test-oracles-and-falsification)).

## Tier 1: Static analysis and types

Formatting, lint, and type checks first where available: they decide shape and many invariants cheaply. They cannot
decide behavior or ordering, so do not stop there when behavior is the risk.

## Tier 2: Dynamic tests

Observable behavior, in order: examples (unit/integration), then property-based tests for a domain invariant. Skip a
layer Tier 1 already enforces or explicit examples exhaust.

## Tiers 3 and 4: formal verification

Tier 3 applies when a decidable question needs every case, a witness, or interleavings tests cannot reach, within a
bound; Tier 4 when an invariant must hold unbounded and a counterexample is too costly for testing. Neither when an
earlier tier decides the property, examples exhaust the domain, or the model would only restate the implementation
(Tier 4 also rarely pays for I/O-heavy or rapidly changing code). The stack is four pillars, split by what is verified
and how far the proof reaches:

|                                  | Tier 3: Bounded & automated                                                                   | Tier 4: Unbounded mathematical proof                                                                                             |
| -------------------------------- | --------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| **Design / specification model** | `z3-solver` (rule/regex contradiction and overlap); Quint (concurrent / state-machine design) | `Lean 4` (specification proofs + proved test oracle cross-checked against production code via differential PBT, AWS Cedar style) |
| **Production code directly**     | `Kani` (Rust bounded model checking; other languages rely on PBT + `z3-solver`)               | Out of scope for normal repositories; deductive verifiers only for OS-kernel or cryptographic-primitive class code               |

For Tier 4 proofs (such as Lean 4):

- Guard against vacuous specifications by checking with a negative lemma that a trivial or degenerate witness (e.g. `fun _ => x`) cannot satisfy the specification.
- In the PR body, state each theorem in plain language with explicit quantifier order (`∀`/`∃`) so humans review the theorem statement rather than the proof script.

## Tier 5: Deterministic-path non-deterministic judgment

What no earlier tier can decide: requirement interpretation, architecture, novel risk. Prefer a fixed-question
judgement such as `jev-lint` over open-ended AI review, for the residual question only. Never ask a model to re-judge
a lint, type, test, or proof result a machine already decided.

## Tier 6: Non-deterministic guidance

Last, to constraints and choices no earlier tier can take: when to escalate, which option fits, and handoffs between
skills, carried as prose in `SKILL.md` and `AGENTS.md`. Guidance is not evidence; when part of a cycle becomes fixed
and checkable, move it to an earlier tier and delete the prose.

## Ownership

This reference chooses the tier; language style skills name the tools — PBT and mutation tools, Kani in
[rust-style](../../rust-style/references/testing.md), direct SMT via `z3-solver` in
[python-style](../../python-style/references/testing.md). Name Quint or Lean 4 invocations in the project that adopts
them.
