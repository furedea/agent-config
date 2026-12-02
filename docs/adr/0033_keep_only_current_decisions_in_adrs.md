---
date: 2026-12-02
related: [ADR-0021, ADR-0023]
---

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

The ADR format and the check that enforces it were decided earlier, in two ADRs whose rationale still holds but whose
lifecycle half does not. This ADR replaces both. Which decisions does an ADR directory hold, what happens when one
is replaced, and which format and check carry that?

## Considered Options

* Every ADR present is in force; replace a decision with a new ADR and delete the old one
* Keep `status`, `supersedes`, `superseded-by`, `partly-superseded-by`, and `amended` in the front matter (the previous
  decision)
* Keep the front matter and also fail a change that removes, renumbers, or rewrites an accepted ADR's body (the previous
  decision)
* Format: [MADR](https://github.com/adr/madr), minimal variant, with the metadata in YAML front matter
* Format: the one-sentence Y-Statement with a bulleted metadata block, Nygard's original format (Context, Decision,
  Status, Consequences), or a third-party ADR CLI to create and manage the files
* Check: a Python command packaged with Nix in this repository, validating against a JSON Schema, run by the edit hook
  and by CI
* Check: about 280 lines of bash in a composite action of `furedea/reusable-workflows`, or markdownlint front-matter
  rules only

## Decision Outcome

Chosen option: "Every ADR present is in force; replace a decision with a new ADR and delete the old one", because the
directory then states only what holds, an agent that searches it cannot meet a retired decision, and nothing has to be
kept in step with the code: the implementation state is the code, and the history of a replaced decision is git's.
The format stays MADR minimal and the check stays a Nix-packaged Python command, for the reasons under Considered
Options.

* An ADR has no status. A decision is written in the change that implements it, so there is no `proposed`; a decision
  that is not implemented is an Issue, not an ADR.
* To replace a decision, write a new ADR whose Considered Options names the dropped approach and why it was dropped,
  and delete the old ADR in the same change. When only a detail of an ADR is replaced and its Chosen option still holds,
  delete only that detail from the old ADR, and write a new ADR only when the new detail's reason meets the ADR bar.
  When the Chosen option itself changed, replace the whole ADR.
* An ID is never reused, whether or not its file still exists.
* Front matter: `date` is required; `related` (ADR IDs, `dotfiles/ADR-NNNN` for another repository), `decision-makers`,
  `consulted`, and `informed` are optional. The ID comes from the file name `NNNN_words.md`. The title line is
  `# <short title>` without an ID. New ADRs start from the vendored minimal template in
  `agents/skills/adr/references/template.md`; the full-variant sections are added only when needed. Existing
  Y-Statement ADRs keep their bodies until they are rewritten for another reason.
* `adr-check` (`tools/adr-check/`, built by `nix/adr_check.nix` as `packages.<system>.adr-check`) validates each front
  matter against `tools/adr-check/src/adrcheck/front_matter.schema.json`, reports the five legacy keys as errors that say
  to remove the key and to delete a replaced ADR, and checks across files that IDs are unique and that every unprefixed
  `related` ID exists. With `--base <commit>` it also fails when an ADR added since that commit takes an ID that history
  removed before it. Removing and rewriting ADRs is allowed.
* The input is the fixed shape only. A file that does not match is a violation and is never interpreted, and IDs with a
  repository prefix are not resolved.
* The command is a Python project with its own `tools/adr-check/pyproject.toml`, the one place that declares its name,
  version, dependencies (`jsonschema`, `ruamel.yaml`), and entry point; it is a uv workspace member so that ty, ruff, and
  the tests see the same dependencies. The hooks stay standard-library-only and call the command; `lint_format.py` runs it,
  without `--base`, on the directory of an edited or deleted `docs/adr/*.md` and returns the findings as context without
  blocking, as ADR-0021 specifies for static rules. The reuse check needs a base commit, so only CI enforces it: the `adr-lint` workflow of
  `furedea/reusable-workflows` runs `nix run github:furedea/agent-config/<sha>#adr-check -- --base <base> docs/adr`.
* Section structure and links are checked by markdownlint MD043 and `lychee --offline` in CI, and writing quality by the
  advisory Jev rules.

### Consequences

* Good, because every ADR present is true now, and no field can go stale.
* Good, because the skill shrinks to judgement: write the ADR in the implementing change, delete what it replaces.
* Good, because a change to the shape is a change to one schema file, with a test, and the hook and CI cannot disagree
  about it.
* Bad, because the text of a replaced ADR is found only in git (`git log --diff-filter=D -- docs/adr`), and the new ADR
  must carry the dropped approach and its reason so that a reader does not need it.
* Bad, because nothing now guards an accepted ADR against a wrong edit; review is the only guard.
* Bad, because the reuse check reads git history: it exits with "cannot read" on a shallow clone, so CI must fetch the
  full history.
* Bad, because git cannot tell an ADR that was renamed and rewritten heavily from a replacement by a different
  decision, so such a change is reported as an ID reuse. This was accepted over treating a same-ID delete and add as a
  rename, which would let a replacement keep a removed ID. The message names the way out: keep the file name while
  rewriting, or rename in a separate change, where git's rename detection applies. Conversely, a replacement that shares most of its text with the removed ADR is paired by git as a
  rename and passes.
* Bad, because the reuse check looks at history up to the base commit, so an ID that a change itself adds and removes can
  be taken again within the same change; counting it would report an ADR that is merely renamed after it was first
  committed.
* Bad, because the command exists only where Nix provides it; the hook stays silent without it, so a machine without the
  package gets the CI verdict only.
* Bad, because the command runs on the stable channel's Python, not the 3.15 of the hooks, and its source must stay valid
  there.

## More Information

Dropped for these reasons:

* Status and supersession keys: `status` is a hand-written copy of what the code and git hold. In dotfiles all eight
  `proposed` ADRs were implemented without anyone updating them, and 21 of 54 stayed as `superseded` or `deprecated`
  beside the ADRs that replaced them.
* Protecting accepted bodies: it preserved a history that git already keeps, forced every correction into an `amended`
  entry or a new ADR, and kept a wrong decision in the directory until a successor existed.
* Y-Statement: one sentence grows unreadable as a decision gains reasons, rejected alternatives have no place of their
  own, and the metadata is free text that no tool can read. Nygard's format has no place for rejected options.
  adr-tools was last released in 2018, `adrs` is small, and the tools that MADR lists support only MADR 2.1.2. MADR gives
  a place to each thing the `adr` skill demands (rejected alternatives in Considered Options, the justification in
  `Chosen option: "X", because Y`, the trade-off in Consequences), and the 2026 study arXiv 2604.27333 rated it strongest for
  rationale depth, which matters more here than writing cost because agents write the ADRs.
* Bash in a composite action: it runs only in CI, so the agent finds out after pushing, and it parses YAML and follows
  references badly. Markdownlint cannot compare files or read git history, so it leaves ID uniqueness and reuse
  unchecked.
