# Keep only current decisions in ADRs

## Context and Problem Statement

Agents write ADRs, and people and agents read them to learn why the source is the way it is. An ADR with a `status`
front-matter key, supersession keys, and a protected accepted body keeps three facts that code and git already hold: whether
the decision is implemented, what replaced it, and what it said before. Written by hand, those copies drift. In
`furedea/dotfiles` (checked 2026-12-02), 25 of 54 ADRs were accepted, 19 superseded, 2 deprecated, and 8 proposed; all
eight proposed ADRs (0046, 0047, 0049–0054) were merged with their implementing pull requests (#495–#527) and never
updated. A superseded ADR that stays in the directory still reads as an instruction, so an agent that searches
the directory can follow a decision that no longer holds. The idea comes from mattpocock/skills (commit 8755a4c,
issue 822): the code says what is, and an ADR adds only the why.

Which decisions does an ADR directory hold, what happens when one is replaced, which format carries that, and what
checks it?

## Considered Options

- Every ADR present is in force; an ADR is plain MADR minimal with no front matter; replace a decision with a new ADR
    and delete the old one; `adr-lint` of `furedea/reusable-workflows` is the only check
- Keep `status`, `supersedes`, `superseded-by`, `partly-superseded-by`, and `amended` in the front matter
- Keep the front matter and also fail a change that removes, renumbers, or rewrites an accepted ADR's body, with a
    Python command, `adr-check`, packaged with Nix in this repository and run by an edit hook and by CI
- Shrink the front matter to `date` and `related`, and keep `adr-check` to validate it
- Keep that shrunk front matter and `adr-check`, with a `ci.yml` change that makes `adr-lint` run the `adr-check` of
    the same commit
- Format: the one-sentence Y-Statement with a bulleted metadata block, Nygard's original format (Context, Decision,
    Status, Consequences), or a third-party ADR CLI to create and manage the files
- Check: about 280 lines of bash in a composite action, or markdownlint front-matter rules only

## Decision Outcome

Chosen option: "Every ADR present is in force; an ADR is plain MADR minimal with no front matter; replace a decision
with a new ADR and delete the old one; `adr-lint` is the only check", because the directory then states only what holds,
an agent that searches it cannot meet a retired decision, and nothing has to be kept in step with the code: the
implementation state is the code, the date and the history of a replaced decision are git's, and a related ADR is a
link in the body.

- An ADR has no front matter and no status. A decision is written in the change that implements it, so there is no
    `proposed`; a decision that is not implemented is an Issue, not an ADR.
- To replace a decision, write a new ADR whose Considered Options names the dropped approach and why it was dropped,
    and delete the old ADR in the same change. When only a detail of an ADR is replaced and its Chosen option still holds,
    delete only that detail from the old ADR, and write a new ADR only when the new detail's reason meets the ADR bar.
    When the Chosen option itself changed, replace the whole ADR.
- An ID is never reused, whether or not its file still exists, and an ADR file is never renamed. The ID comes from the
    file name `NNNN_words.md`. The title line is `# <short title>` without an ID.
- A related ADR is a link in the body, which lychee checks; bare "ADR-NNNN" text is not checked and is not used.
- New ADRs start from the vendored minimal template in `agents/skills/adr/references/template.md`; the full-variant
    sections are added only when needed. Existing Y-Statement ADRs keep their bodies until they are rewritten for another
    reason.
- The `adr-lint` workflow of `furedea/reusable-workflows` (v2.0.0 and later) checks ADRs without depending on this
    repository: markdownlint, the MADR heading structure from ADR 27 on, lychee, and a file check that fails on a file
    name other than `NNNN_words.md`, a duplicate ID, any front matter, and, on a pull request, an added ADR whose ID
    history already used. Writing quality is checked by the advisory Jev rules.

### Consequences

- Good, because every ADR present is true now, and no field can go stale.
- Good, because the skill shrinks to judgement: write the ADR in the implementing change, delete what it replaces.
- Good, because this repository carries no ADR tool and no edit hook for one, and a tool change and an ADR migration
    no longer need to land in two repositories.
- Bad, because the text of a replaced ADR is found only in git (`git log --diff-filter=D -- docs/adr`), and the new ADR
    must carry the dropped approach and its reason so that a reader does not need it.
- Bad, because nothing now guards an accepted ADR against a wrong edit; review is the only guard.
- Bad, because the file check and the reuse check run only in CI; an agent finds a bad file name or a leftover front
    matter after pushing.
- Bad, because git cannot tell an ADR that was renamed and rewritten heavily from a replacement by a different
    decision, so a rename with a large edit is reported as an ID reuse; the way out is to keep the file name.

## More Information

Dropped for these reasons:

- Status and supersession keys: `status` is a hand-written copy of what the code and git hold. In dotfiles all eight
    `proposed` ADRs were implemented without anyone updating them, and 21 of 54 stayed as `superseded` or `deprecated`
    beside the ADRs that replaced them.
- Protecting accepted bodies: it preserved a history that git already keeps, forced every correction into an `amended`
    entry or a new ADR, and kept a wrong decision in the directory until a successor existed.
- `date` and `related` front matter checked by `adr-check`: both copy what git (the date) and the body links (the
    relations) already hold, and a typo in a related ID was the only thing the check added over lychee.
- The `ci.yml` change that runs `adr-lint` with the `adr-check` of the same commit: the chain from this repository to
    `furedea/reusable-workflows` to each caller pinned `adr-check` two steps away, so a tool change and the migration it
    needed could not merge in one pull request, and the change only worked around that chain. The remaining checks fit in
    `adr-lint`, so the tool, its Nix package, and the edit hook were deleted.
- Y-Statement: one sentence grows unreadable as a decision gains reasons, rejected alternatives have no place of their
    own, and the metadata is free text that no tool can read. Nygard's format has no place for rejected options.
    adr-tools was last released in 2018, `adrs` is small, and the tools that MADR lists support only MADR 2.1.2. MADR gives
    a place to each thing the `adr` skill demands (rejected alternatives in Considered Options, the justification in
    `Chosen option: "X", because Y`, the trade-off in Consequences), and the 2026 study arXiv 2604.27333 rated it strongest for
    rationale depth, which matters more here than writing cost because agents write the ADRs.
- Bash in a composite action alone, or markdownlint alone: bash with only front-matter parsing found problems in CI only
    and read YAML badly; markdownlint cannot compare files or read git history. Both are now used for what each does
    well, in `adr-lint`.

Related: [ADR-0021](0021_enforce_prose_rules_with_each_tools_own_checks_that_report_before_they_block.md),
[ADR-0023](0023_place_skill_responsibilities_at_the_earliest_sufficient_tier.md).
