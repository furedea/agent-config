# Remove coding guideline prose covered by model rules across all languages

## Context and Problem Statement

The previous decision kept the prose of every model-judged rule in `agents/AGENTS.md` and the style skills because a
small fixture set could not justify deleting it. Since then, six `# Coding Guidelines` items have a model rule in each
of the four primary languages (Python, TypeScript, Go, and Rust). Replaying all 78 rule suites (720 cases) gives 338
true positives, 1 false positive, 3 false negatives, and 378 true negatives: precision 0.9971, recall 0.9912, accuracy
0.9944. `agents/AGENTS.md` is appended to every child session's system prompt, so each duplicated bullet is a standing
cost. Should a guideline whose rule is verified across all four languages stay in the file?

This decision replaces only the previous decision's rule that the prose of a model-judged rule stays in
`agents/AGENTS.md`. The rest of that decision stands: model-judged rules are advisory, never promoted to a gate that
blocks every time, and a rule that must block is restated as a static check.

## Considered Options

- Keep the prose of every model-judged rule in `agents/AGENTS.md`, regardless of language coverage or eval accuracy
    (the previous decision)
- Remove a `# Coding Guidelines` bullet from `agents/AGENTS.md` once a model rule covers it in all four primary
    languages with verified `jev-lint eval --replay` accuracy

## Decision Outcome

Chosen option: "Remove a `# Coding Guidelines` bullet from `agents/AGENTS.md` once a model rule covers it in all four
primary languages with verified `jev-lint eval --replay` accuracy", because the duplicate prose adds standing prompt
cost while the four-language rules and their recorded replay baseline already carry the guideline, and the baseline
bounds both false positives and false negatives.

- A bullet, or a clause of a bullet, is removed only when `agents/hooks/lint/model-rules/` has a rule for it in Python,
    TypeScript, Go, and Rust, and the rule's eval fixtures are replayed without a key by `jev-lint eval --replay`.
    Coverage in fewer languages or without a recorded baseline leaves the prose in `agents/AGENTS.md`.
- Architectural and process guidance remain in `agents/AGENTS.md` even when related rules exist, because the rules judge
    local code shapes rather than decisions about the repository.
- The first step under this decision removes six items from `# Coding Guidelines`: separate object
    creation/configuration from execution logic, single-purpose functions with short variable lifetimes, command/query
    naming, minimizing comments and docstrings, Law of Demeter, and keeping raw mutable collections unexposed. The
    remaining architectural and process guidance is unchanged.

### Consequences

- Good, because `agents/AGENTS.md` carries fewer duplicated instructions in every session's prompt.
- Good, because the removal bar is explicit and measured rather than a judgement call per bullet.
- Bad, because a removed guideline now depends on an advisory model rule and review rather than prose in the prompt,
    so a model miss is caught only later.
- Bad, because a rule's coverage and baseline must be rechecked before a language changes or a rule is removed.

## More Information

Related: [ADR-0020](0020_adopt_jev_lint_for_rules_only_a_model_can_judge.md),
[ADR-0021](0021_enforce_prose_rules_with_each_tools_own_checks_that_report_before_they_block.md),
[ADR-0033](0033_keep_only_current_decisions_in_adrs.md). Issue #390 tracks the revision.
