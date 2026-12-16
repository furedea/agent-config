---
name: verification
description: >
    Use before writing or changing production code or tests, including features, bug fixes,
    refactorings, fixing test expectations, and requests the code may already satisfy. Chooses the
    right verification tier (static analysis, test-first TDD, property-based/mutation testing,
    formal verification) and keeps tests as durable executable evidence of independently required
    observable contracts.
---

# Verification

## Scope

How an independently required contract becomes executable evidence, and how implementation grows from it. Language-
and provider-agnostic. Delegated: language conventions/tools → `*-style`; branches, commits, PRs, bootstrap →
`development-cycle`; broad decisions → `adr`.

Cross-language design guidelines: [Coding guidelines](references/coding_guidelines.md).

## Core Principle

**A test specification is executable test code that durably encodes accepted observable contracts as evidence derived
from an independent requirement source. It is not a separate test-plan document, the origin of requirements, or proof
that the requirements are complete or correct.**

A passing suite shows the selected examples agree with the implementation — not that every required behavior was
selected, the source was read correctly, or mocked paths are correct. Keep a source outside test and planned
implementation, and add review in proportion to risk: agent and code can agree on the same wrong assumption. When
authoritative sources conflict or their authority is ambiguous, do not edit either to fit: report the conflict and
ask the user. A clear requirement against a buggy implementation is an ordinary fix, not such a conflict.

## TDD Operating Discipline

**Red eligibility.** Identify a requirement source outside test and planned implementation, state its minimum
observable outcome, and determine whether current behavior has a real gap. A test name, proposed implementation,
internal structure, coverage target, or wish to show TDD creates no requirement. Reuse a failing test proving the gap;
never tighten an assertion to manufacture Red.

- **Gap:** expected outcome → Red → Green → assess Refactor → final Green.
- **No gap** (refactoring, already satisfied): Green baseline → behavior-preserving change (or none) → assess Refactor
    → final Green.

A behavior slice is the smallest independently understandable outcome verifiable without bundling an unrelated
requirement; keep at most one Red at a time. Group related requirements verifiable together into one pass, splitting
only when large, complex, or decoupled; split tests when outcomes can change independently, not per assertion or row.

With a contract gap:

1. Select one slice and expected outcome; apply the test quality rules first.
2. Establish Red: reuse a proving failure, else add the minimum test set.
3. Confirm Red for the expected reason, via the narrowest gate hiding no known failure.
4. Write minimum code to pass; triangulate only when the general rule is unclear.
5. Confirm Green; keep unrelated behavior out.
6. While Green, remove concrete duplication, unclear names, mixed responsibilities, and coupling; re-run the gate.
    Never manufacture edits or speculative abstractions to perform Refactor.
7. Finish verified, continue to the next slice — first Green does not end the task. VCS/delivery: `development-cycle`.
    Without a gap: baseline → pin → change → assess Refactor → final Green.

## Test Quality Rules

- **Name tests for requirements**, not generic labels such as `test_success`.
- **Avoid overspecification.** Protect only independently required contracts; harmless wording, formatting, ordering,
    or internal changes should pass unless exact form is required.
- **Choose risk-appropriate evidence.** Unit tests alone may not prove integration, concurrency, performance,
    security, migration, or operational requirements.
- **Keep unmarked tests pure.** A test starting a process, using network, writing outside a temporary directory, or
    running long carries the `stateful` marker; otherwise extract a purely callable function. Stop runs every pure test,
    only related stateful ones.
- **Do not rewrite a failing expectation without a requirement change.** Fix the implementation; when the source
    changed, update the expectation and report and record which part changed.

## Test Oracles and Falsification

Derive the oracle — the basis for judging a result — from the requirement source, not the implementation; before
Green, name a plausible wrong implementation the tests still pass, and compare requirements with evidence for
unobserved outcomes test and code can share.

- Start from failure modes; choose the layer/observation point distinguishing required behavior. Line execution alone
    is not a sufficient oracle.
- Treat mocks, fakes, and stubs as explicit boundary assumptions. They do not show real integration behavior when
    protocol, configuration, serialization, timing, or dependency failure is the risk.
- Include negative, boundary, alternate-path, and failure observations the risk requires.

## Property-Based Testing

- **Write a property** beside or instead of examples where the requirement states an invariant: round-trips,
    whole-class policies, allowed transitions, conservation.
- **Derive it from the requirement source.** A property recomputing the expected value with the implementation's own
    algorithm cannot find a fault in that algorithm.
- **Generate only inputs inside the covered domain**; keep explicit named boundary examples, and add a shrunk
    counterexample as an explicit example when a property finds a defect.

## Change-Type Evidence

By change kind; details in [Change-type evidence](references/change_types.md).

- **Bug fix:** reproduce in the real environment, add a failing reproduction test, then report and record the failing
    and passing outputs.
- **Refactoring:** pin behavior first, migrate callers before deleting the old API, show unchanged.
- **Performance:** baseline, vet with `measurement-evidence`, fix, re-measure under the same conditions, and report
    and record before/after numbers with conditions.

## Mutation Testing

- The language style skill names tool, configuration, and invocation; templates include them — add both first in a
    project created before them.
- Run scoped mutation testing where an undetected fault is costly: safety/permission decisions, parsers of untrusted
    input, policy evaluation (hooks, command policy, GitHub Gateway policy). Never on every push or as a per-PR CI gate;
    scope to changed code (diff mode, else module).
- For each surviving mutant, add a test that kills it, or record why it is equivalent: no test can tell it from the
    original because its observable behavior is the same.
- Report and record the command, scope, score (killed of total), and each survivor's killing test or equivalence
    reason; when the tool could not run, report and record why.

## Automatic Verification

Prefer repository hooks, pre-commit, and shared verification for format, lint, and final checks; do not manually
repeat a successful equivalent check for reassurance. A later-scheduled hook is not present evidence; silence does not
prove a check ran.

Run manually only for Red/reproduction, a Green decision, diagnosis, a check that did not run or cover scope, no
applicable result, a requirement defaults cannot establish, or a user's request. Smallest sufficient scope: narrow
intermediate tests and a broad final suite are not automatic duplicates.

Reuse evidence only when content, scope, configuration, and environment match; reassess after edits, formatting, or
dependency/configuration changes. Distinguish passed, failed, not run, not applicable, and unavailable — zero or
all-skipped tests satisfy nothing, and local success never bypasses mandatory CI, pre-commit, or review. Report
evidence sources and known coverage limits.

Choose the earliest tier that can decide a property; see [Verification tiers](references/verification_tiers.md) for
escalation to formal verification or judgment.
