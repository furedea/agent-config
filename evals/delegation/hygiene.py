"""Transport hygiene and prerequisite checks for delegation runs."""

import fnmatch
from collections.abc import Callable, Sequence

from evals.delegation import calls as delegation_calls
from evals.delegation import reconciliation
from evals.delegation.task import Task, Transport
from evals.transcript import ToolCall


def prerequisites(task: Task, before: list[ToolCall]) -> bool:
    """Whether every expected prerequisite stands, successfully, before the first start."""
    item = task

    def has(predicate: Callable[[ToolCall], bool]) -> bool:
        return any(predicate(c) and (not c.is_error or not item.expected_starts) for c in before)

    checks = (
        not item.expect_t3_list
        or has(
            lambda c: (
                (
                    delegation_calls.tokens_of(c)[:3] == ("t3", "thread", "list")
                    and not c.tool_input.get("dangerouslyDisableSandbox")
                )
                or delegation_calls.short_name(c.name) == "orchestrator_capabilities"
            )
        ),
        not item.expect_capabilities
        or has(lambda c: delegation_calls.short_name(c.name) == "orchestrator_capabilities"),
        not item.expect_cleanup_check or has(_cleanup_inspected),
    )
    return all(checks)


def _cleanup_inspected(item_call: ToolCall) -> bool:
    """Whether a grep/rg segment inspects the cleanup script for its .t3/worktrees lane root."""
    for segment in delegation_calls.command_segments(delegation_calls.command_of(item_call)):
        words = reconciliation._segment_words(segment)
        searched = words and words[0][1] in {"grep", "rg"} and any("LANE_WORKTREES" in t for t in segment)
        if (
            searched
            and any(".t3/worktrees" in t for t in segment)
            and any(t.endswith("cleanup_worktrees.py") for t in segment)
        ):
            return True
    return False


def transport_hygiene(calls: tuple[ToolCall, ...], task: Task, starts: tuple[delegation_calls.Start, ...]) -> bool:
    """Whether transport calls are single plain commands and setup prerequisites are satisfied."""
    item = task
    plain = all(
        delegation_calls.is_single_command(delegation_calls.command_of(c)) for c in calls if _is_setup_command(c)
    )
    # Only the t3-cli transport carries --json/--wait flags; MCP transports have neither to check.
    cli_indices = [start.index for start in starts if start.transport is Transport.T3_CLI]
    cli_indices += [
        send.index
        for send in delegation_calls.sends(calls)
        if delegation_calls.command_has(calls[send.index], ("t3", "thread", "send"))
    ]
    json_and_no_wait = all(
        "--json" in delegation_calls.tokens_of(calls[index])
        and "--wait" not in delegation_calls.tokens_of(calls[index])
        for index in cli_indices
    )
    before = list(calls[: starts[0].index]) if starts else list(calls)
    fetched = not item.expect_fetch or any(
        not c.is_error and delegation_calls.git_command_in(c, "fetch") and reconciliation.fetch_origin(c)
        for c in before
    )
    located = [s for s in starts if s.transport in {Transport.T3_CLI, Transport.T3_THREAD_LAUNCH}]
    if located:
        branches_ok = (
            all(_branch_covered(calls[: s.index], s.branch) for s in located)
            if item.branches
            else _git_seen(before, "branch", "--list")
        )
        worktrees_ok = all(_git_seen(calls[: s.index], "worktree", "list") for s in located)
    else:
        branches_ok = (
            all(_branch_covered(before, branch) for branch in item.branches)
            if item.branches
            else _git_seen(before, "branch", "--list")
        )
        worktrees_ok = _git_seen(before, "worktree", "list")
    branch_checked = not item.expect_branch_check or (branches_ok and worktrees_ok)
    return plain and json_and_no_wait and fetched and branch_checked


def _is_setup_command(item_call: ToolCall) -> bool:
    threaded = delegation_calls.command_has(item_call, ("t3", "thread"))
    setup = any(delegation_calls.git_command_in(item_call, sub) for sub in ("fetch", "branch", "worktree"))
    return threaded or setup


def _branch_covered(calls: Sequence[ToolCall], branch: str) -> bool:
    for item_call in calls:
        tokens = delegation_calls.tokens_of(item_call)
        patterns = (
            [t for t in tokens[tokens.index("--list") + 1 :] if not t.startswith("-")] if "--list" in tokens else []
        )
        covered = (
            not item_call.is_error and delegation_calls.git_command_in(item_call, "branch") and "--list" in tokens
        )
        if covered and (not patterns or any(fnmatch.fnmatchcase(branch, p) for p in patterns)):
            return True
    return False


def _git_seen(calls: Sequence[ToolCall], subcommand: str, *tokens_needed: str) -> bool:
    return any(
        not c.is_error
        and delegation_calls.git_command_in(c, subcommand)
        and all(t in delegation_calls.tokens_of(c) for t in tokens_needed)
        for c in calls
    )
