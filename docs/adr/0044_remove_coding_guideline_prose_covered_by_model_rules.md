# Remove coding guideline prose covered by model rules across all languages

## Context and Problem Statement

An earlier decision kept the prose of every model-judged rule in `agents/AGENTS.md` and the style skills because a
small fixture set could not justify deleting it. Since then, model rules cover the cross-language coding guidelines
with recorded replay baselines across the four primary languages (Python, TypeScript, Go, and Rust). `agents/AGENTS.md`
is appended to every child session's system prompt, so each duplicated bullet is a standing cost. Should a guideline
whose rule is verified across all four languages stay in the file, and where should the remaining design guidance
live?

This decision replaces only that earlier rule that the prose of a model-judged rule stays in `agents/AGENTS.md`.
The retained rule stands on its own: model-judged rules are advisory, never promoted to a gate that blocks every
time, and a rule that must block is restated as a static check.

## Considered Options

- Keep the prose of every model-judged rule in `agents/AGENTS.md`, regardless of language coverage or eval accuracy
    (the previous decision)
- Remove a `# Coding Guidelines` bullet from `agents/AGENTS.md` once a model rule covers it in all four primary
    languages with verified `jev-lint eval --replay` accuracy
- Move the retained cross-language coding guidelines out of `agents/AGENTS.md` into the verification reference, keep
    the file to process pointers, and lean on deterministic hooks or the owning skill where they already enforce a rule

## Decision Outcome

Chosen option: "Move the retained cross-language coding guidelines out of `agents/AGENTS.md` into the verification
reference, keep the file to process pointers, and lean on deterministic hooks or the owning skill where they already
enforce a rule", because the duplicate prose adds standing prompt cost while the model rules, hooks, and skills carry
the guidelines, and on-demand references keep the design advice available without loading it into every session.

- `agents/AGENTS.md` keeps only three flat process bullets: the response language, Japanese punctuation, and the
    `development-cycle` and `verification` workflow pointers.
- The retained cross-language design guidelines live once in
    `agents/skills/verification/references/coding_guidelines.md`, linked from the verification skill.
- The English documentation, code-comment, and commit-message rule lives in
    `agents/skills/development-cycle/references/commits.md`; a squash-merge commit body is the Japanese PR body.
- The external web-fetch rule is enforced deterministically by the command hooks
    (`agents/hooks/lib/command_objections.py` and `agents/hooks/rules/allowed_commands.json`) and bridged to `pi`.
- A bullet is removed on model-rule coverage only when `agents/hooks/lint/model-rules/` has a rule for it in Python,
    TypeScript, Go, and Rust, and the rule's eval fixtures are replayed without a key by `jev-lint eval --replay`.
    Coverage in fewer languages or without a recorded baseline leaves the prose in its owning skill.
- Ten rules have full four-language coverage: six from PR #443 (`construction-separate-from-execution`,
    `function-single-purpose`, `command-query-naming`, `no-comment-restating-code`,
    `no-reaching-through-collaborators`, `no-exposed-mutable-collection`) and four from PR #447
    (`no-function-extraction-merely-to-shorten`, `no-parameter-mirror-type`, `no-raw-collection-with-invariants`,
    `no-entity-without-stable-identity`). `parse-raw-input-once-at-boundary` exists only for Go and Rust, so the
    boundary-parse guideline stays in `coding_guidelines.md`.
- Model-judged rules remain advisory and are never promoted to a gate that blocks every time.

### Consequences

- Good, because `agents/AGENTS.md` carries only three process bullets in every session's prompt.
- Good, because cross-language design guidance remains available in the verification skill without duplicating it in
    the always-loaded instructions.
- Bad, because a removed guideline now depends on an advisory model rule, a hook, or review rather than prose in the
    prompt, so a model miss is caught only later.
- Bad, because a rule's coverage and baseline must be rechecked before a language changes or a rule is removed.

## More Information

Related: [ADR-0020](0020_adopt_jev_lint_for_rules_only_a_model_can_judge.md),
[ADR-0021](0021_enforce_prose_rules_with_each_tools_own_checks_that_report_before_they_block.md),
[ADR-0033](0033_keep_only_current_decisions_in_adrs.md). Issue #390 tracks the revision.
