---
name: tsdd
description: >
    Test-Specification-Driven Development: use before writing or changing production code or tests,
    including features, bug fixes, refactorings, and requests the code may already satisfy. Defines
    tests as durable executable evidence of independently required observable contracts and applies
    TDD by behavior slice.
---

# Test-Specification-Driven Development (TSDD)

## Scope

This repository-specific TDD profile governs the methodology layer of day-to-day coding work: how
an independently required contract becomes executable evidence and how implementation grows from
that evidence. It is deliberately language- and provider-agnostic.

Out of scope and delegated elsewhere:

- Language-specific conventions, commands, mock libraries, fixtures, lint rules, assertion style,
    and package managers → the relevant `*-style` skill and project coding rules.
- Branches, commit authorization and boundaries, commit messages, pushes, and pull requests → the
    `development-cycle` skill.
- Project and CI bootstrap before this methodology applies → the `development-cycle` skill.
- Information authority, durable prose placement, duplication, traceability, temporary briefs, and
    agent entry maps → the `source-of-truth` skill.
- Changes that introduce, reverse, or review a broad decision or durable constraint → the `adr`
    skill, which owns decision selection, repository inspection, layout, status, supersession,
    templates, and workflow.

If a rule starts feeling like a language-specific command, VCS operation, or ADR procedure, it
belongs in the owning skill rather than here.

## Core Principle

**A test specification is executable test code that durably encodes accepted observable contracts
as evidence derived from an independent requirement source. It is not a separate test-plan
document, the origin of requirements, or proof that the requirements are complete or correct.**

TDD is the operating discipline used to grow the test specification one independently
understandable behavior slice at a time.

A passing suite shows that the selected examples agree with the current implementation. It does not
show that every required behavior was selected, that the requirement source was interpreted
correctly, or that disabled, mocked, and unobserved paths are correct. Preserve a requirement source
outside the test or planned implementation, and apply human review or independent evaluation in
proportion to the risk. This is especially important for AI coding agents, which can make a test
and its implementation agree on the same wrong assumption. TSDD uses executable evidence,
independent sources, types, review, and risk-appropriate verification together: the evidence
supplies fast objective feedback, and the other layers anchor it to the intended system.

## TDD Operating Discipline

### Before the first production edit

Decide which case the request is, then read the evidence it needs from a test run before changing
production code:

- **Feature or bug fix (a gap):** for each requirement in the request, write a test whose expected
    value comes from the request and that a plausible wrong implementation, such as an off-by-one
    boundary, a missing case, or the wrong branch, would fail. Run it and read the failure (Red).
- **Refactoring (no gap):** list the behaviors the change could break and add a characterization
    test for each one no test pins yet. Run the suite and see it pass (Green).
- **Already satisfied (no gap):** change no production code. When no test observes the behavior the
    request names, add a passing test that does, so a regression would fail it.

### Red eligibility

Before choosing a development path:

1. Identify a requirement source outside the test and planned implementation.
2. State the minimum observable outcome required by that source before arranging test data or
    choosing an implementation.
3. Determine whether current behavior has a real gap from that outcome.

Use an independent requirement source, such as an explicit user request or tracked defect. Apply
the `source-of-truth` skill when its authoritative home, durable traceability, or relationship
to a conflicting source requires judgment. A test name, proposed implementation, internal
structure, coverage target, or desire to demonstrate TDD does not create a requirement.

- **Gap exists** → Expected outcome → Red → Green → assess Refactor → final Green.
- **No gap exists** → Green baseline → behavior-preserving change → assess Refactor → final Green.

Reuse an existing failing test when it already demonstrates the gap. Never add or tighten an
assertion solely to manufacture Red.

### Behavior slices

A behavior slice is the smallest independently understandable outcome that can be implemented and
verified without bundling an unrelated requirement. At most one independent behavior slice should
be Red at a time.

One slice may require a parameterized test, several assertions that observe the same outcome, or a
small set of tests across boundaries. Split tests when their outcomes can change independently, not
merely because there is more than one assertion or example row.

### Cycle with a contract gap

1. **Select one behavior slice and expected outcome.** Apply the test quality rules before writing
    the test.
2. **Establish Red for that slice.** Use an existing failing test when it proves the gap; otherwise
    add the minimum test or tightly related test set.
3. **Confirm Red for the expected reason.** Use the narrowest gate that supplies the needed
    intermediate observation without hiding known failures.
4. **Write the minimum code to pass.** Prefer the obvious implementation; triangulate with another
    example only when the general rule is still unclear.
5. **Confirm Green for the slice.** Keep unrelated behavior out of the change.
6. **Assess and improve the design while Green.** Inspect changed and nearby code for duplication,
    unclear names, mixed responsibilities, and unnecessary coupling. Refactor when a concrete
    improvement is warranted, then re-run the relevant gate. Do not manufacture edits or speculative
    abstractions merely to perform a Refactor step.
7. **Finish in a coherent verified state.** Continue with the next slice while required work
    remains; the first Green does not end the task. VCS recording and delivery are governed by the
    `development-cycle` skill.

### Work without a contract gap

1. Establish the relevant Green baseline using existing evidence when available.
2. Add a passing characterization test only when required behavior needs protection.
3. Make the behavior-preserving change.
4. Assess the design and refactor only when a concrete improvement is warranted.
5. Confirm the relevant final Green state.

## Test Quality Rules

- **Name tests for requirements.** Use names that state the independently required behavior rather
    than generic labels such as `test_success` or `test_case_1`.
- **Avoid overspecification.** Protect only independently required observable contracts. Harmless
    wording, formatting, ordering, and internal structure changes should pass unless exact
    representation is itself required.
- **Do not re-test guarantees already enforced elsewhere.** Test a type or parser invariant at its
    creation boundary instead of repeating it at every consumer.
- **Choose risk-appropriate evidence.** Unit tests alone may not prove integration, concurrency,
    performance, security, migration, or operational requirements.
- **Keep unmarked tests pure.** A test that starts a process, uses the network, writes outside a
    temporary directory, or runs long carries the `stateful` marker; otherwise extract the logic into
    a function a pure test can call. Stop runs every pure test but only the related stateful ones, and
    a project's run-time check may fail an unmarked test that does any of these.
- **Do not rewrite a failing test's expectation without a requirement change.** Fix the
    implementation instead. When the requirement source did change, update the expectation and state
    in the PR which part of the requirement changed.

## Test Oracles and Falsification

A test oracle is the basis for deciding whether an observed result is correct. Derive it from the
independent requirement source and observable contract, not from the implementation under test.
Before accepting Green, try to identify a plausible wrong implementation that could still satisfy
the current tests.

- Compare material requirements with the executable evidence and identify required outcomes that
    have no observation. Tests and implementation can otherwise preserve the same omission or
    misunderstanding.
- Start from relevant failure modes, then choose the test layer and observation point that can
    distinguish the required behavior from a plausible failure. Line execution alone is not a
    sufficient oracle.
- Treat mocks, fakes, and stubs as explicit boundary assumptions. They do not demonstrate real
    integration behavior when protocol, configuration, serialization, timing, or dependency failure
    is part of the risk.
- Include negative, boundary, alternate-path, and failure observations when they are required to
    distinguish an incorrect implementation from the intended behavior. A happy-path Green is not
    sufficient evidence for those risks.
- Use independent review in proportion to risk when the same author or agent derived the tests and
    implementation. This section defines the evaluation questions; the repository or runtime review
    mechanism owns how the review is executed.

## Property-Based Testing

A property-based test states a property that must hold for every input in a domain; the tool
generates inputs and shrinks a failing one to a minimal counterexample.

- Write a property, in place of or beside examples, where the requirement states an invariant:
    a parser and its printer round-trip, a policy decision holds for every input of a class, only
    allowed state transitions occur, or a count or total is conserved.
- Derive the property from the requirement source. A property that recomputes the expected value
    with the implementation's own algorithm cannot find a fault in that algorithm.
- Generate only inputs inside the domain the requirement covers, and keep explicit examples for
    named boundary cases. When a property finds a defect, add the shrunk counterexample as an
    explicit example.
- The language style skill names the tool.

## Change-Type Evidence

Choose evidence by the kind of change. Details are in
[Change-type evidence](references/change_types.md).

- **Bug fix:** reproduce in the real environment, write a failing reproduction test, then show the
    same reproduction passing. Put the failing and passing outputs in the PR. Commit structure
    follows `development-cycle`.
- **Refactoring:** pin current behavior with a characterization or golden test before moving
    structure, migrate callers before deleting the old API, and show behavior is unchanged.
- **Performance:** record a baseline, vet each number with the `measurement-evidence` skill, fix,
    then re-measure under the same conditions. Put before and after numbers in the PR.

## Mutation Testing

Mutation testing checks whether the tests catch plausible faults: a tool changes the code
(flipped operators, altered constants, replaced return values) and reruns the tests. A
surviving mutant marks behavior that no test observes.

- The project templates include the tool and its configuration. In a project created before
    them, add both first. The language style skill names the tool, its configuration, and its
    invocation.
- Run it when a change touches logic where an undetected fault is costly: safety and permission
    decisions, parsers of untrusted input, and policy evaluation, such as agent hooks, command
    policy, and the GitHub Gateway's policy. Do not run it on every push or in the per-PR CI gate.
- Scope the run to the changed code: the tool's diff mode where it has one, otherwise the changed
    module.
- For each surviving mutant, add a test that kills it, or record why it is equivalent: no test can
    tell it from the original because its observable behavior is the same.
- The PR for such a change has a `## Mutation 結果` section with the command, its scope, the score
    (killed of total), and each survivor with the test that now kills it or the reason it is
    equivalent. When the tool could not run, the section says why.
- A high score does not replace oracles derived from the requirements.

## Automatic Verification

Prefer repository-defined hooks, pre-commit, and shared verification for format, lint, and final
checks. Do not manually repeat an equivalent check already successful for the current inputs
merely for reassurance or to supply a final report. A hook scheduled to run later is not present
success evidence; silence alone does not prove that a check ran or passed.

Run checks manually when needed for:

- Reproduction or Red for the expected reason.
- Green evidence needed to decide the next implementation step.
- Failure diagnosis or narrowing its scope.
- Automatic checks that did not run or did not cover the required scope.
- No verification result applicable to the current inputs.
- Requirements the default checks cannot establish.
- A user's request for a particular verification.

Use the smallest scope that meets the purpose. Narrow intermediate tests and a broad final
regression suite have different purposes and coverage; they are not automatically duplicates.

Reuse evidence only when the tested content, check scope, relevant configuration, and execution
environment match. Reassess freshness after code edits, automatic formatting, dependency or
configuration changes. Distinguish passed, failed, not run, not applicable, and unavailable.
Zero tests or all-skipped tests do not satisfy requested verification. Local success never
bypasses mandatory CI, pre-commit, or review.

Direct execution of narrow tests for intermediate decisions is allowed. Report evidence sources and known coverage
limits.

Choose the earliest tier that can decide a property sufficiently; see
[Verification tiers](references/verification_tiers.md) for when to escalate from static and dynamic checks to
formal verification or judgment.

## Enforcement Mechanisms

Only when the user asks to establish or revise TSDD's development workflow, read
[Enforcement mechanisms](references/enforcement.md).
