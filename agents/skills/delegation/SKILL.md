---
name: delegation
description: >
    Use when the user requests, or an approved plan's lanes call for, a plan review or
    implementation in a separate coding-agent session, in another repository or worktree, by
    whatever tool carries it. Not for ordinary local work, a local review, or in-session subagents.
---

# Delegation

Delegate a bounded task to an independent coding-agent session; the originating session owns the
request, evaluates the returned work, and reports the outcome. Starting, prompting, and waiting
are the carrying tool's mechanics, under its own instructions.

## When to Delegate

- Only when the user requests cross-session work or an approved plan's lanes call for it; never
    infer it from an ordinary request, a local review, or a chance to parallelize. Independent lanes
    run in parallel in their own worktrees, same-line lanes in sequence; one writer per checkout.
- Use the configured default worker. Its provider, model, and reasoning effort are fixed by the
    agent configuration, and the guard admits only the approved worker, model, and effort
    combinations. Use another approved worker only when the user explicitly asks for it; never
    switch worker, model, or effort on preference, context, or convenience.
- A review is findings only, never edits: keep review and implementation distinct. Delegation
    alone authorizes no commit, push, or pull request; branches and Git delivery follow
    `development-cycle`, implementation `verification`. An approved plan authorizes its lanes, never merging.
- When delegation cannot start because of a tool constraint or error, report the reason and confirm
    with the user instead of silently implementing directly in this session.

## Brief

The recipient does not inherit this conversation, so make the brief self-contained:

- **Task and requirements:** the outcome; requirements, acceptance criteria, decisions, and
    constraints, with authoritative links and their version (or full text); assumptions separated.
- **Location and input:** absolute path and branch; the exact plan or Issue text, or the
    implementation scope (a stable snapshot for uncommitted code).
- **Scope, out of scope, and threat model:** boundaries and aspects that matter; what is out of
    scope; threat model — where input comes from, what a wrong judgment costs. Decide all three in
    the brief. A review brief says "findings only; do not edit"; findings outside the agreed scope
    or threat model are answered by citing that list, not turned into fixes — never so for P0/P1.
- **Authority and completion:** permitted edits and exclusions, any existing delivery authorization;
    observable acceptance conditions, required verification, and the expected report below.

## Assignments and Reconciliation

A **review** independently compares the proposal with the requirements and repository facts —
missing requirements, unsupported assumptions, wrong boundaries, weak verification. Findings are
severity-ordered, each with section or file/line, violated requirement or failure scenario, impact,
and evidence; hypotheses separate from confirmed findings; none found is stated with scope and limits.

An **implementation** worker confirms root, branch, and dirty state, preserves pre-existing
changes, stays in scope, and returns what changed and how it satisfies the outcome; files, branch,
and authorized commits; checks and results including failures or checks not run; and remaining
blockers. Wait by the carrying tool's means, read the reply, and compare it with the outcome — a
settled session is not completion. Sort findings confirmed, refuted with evidence, or undetermined;
do not repeat a review to manufacture consensus, nor repeat a completed review of the same input
without new grounds. Inspect the actual diff and verification before reporting success; close
only what this assignment created, and report recipient, scope, result, verification, unresolved.
