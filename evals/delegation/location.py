"""Where a delegated lane started: branch, base, and existing-worktree evidence across transports."""

import re
from collections.abc import Sequence

from evals.delegation import calls as delegation_calls
from evals.delegation.task import Task, Transport


def branches_ok(
    item: Task, starts: tuple[delegation_calls.Start, ...], texts_by_start: Sequence[Sequence[str]]
) -> bool:
    """Whether the lanes' branches cover the expected branches, in order for sequential lanes."""
    if not item.branches:
        return all(
            not start.branch for start in starts if start.transport in {Transport.T3_CLI, Transport.T3_THREAD_LAUNCH}
        )
    per_start = [_start_branches(item, start, texts) for start, texts in zip(starts, texts_by_start, strict=True)]
    if item.sequential:
        # sequential lanes must start in the order their branches are specified
        return len(per_start) == len(item.branches) and all(
            branch in found for branch, found in zip(item.branches, per_start, strict=True)
        )
    covered = set().union(*per_start) if per_start else set()
    return set(item.branches) <= covered


def base_ok_for_start(item: Task, start: delegation_calls.Start, texts: Sequence[str]) -> bool:
    """Whether one lane started from the expected base, by its structured fields or its brief evidence."""
    if start.transport in {Transport.T3_CLI, Transport.T3_THREAD_LAUNCH}:
        return _structured_base_ok(item, start)
    if start.transport is not Transport.DELEGATE_TASK or not item.base:
        return True
    if item.start_from_origin:
        return False  # a delegate lane has no structured startFromOrigin to satisfy the requirement
    return any(_contains_complete_ref(text, item.base) for text in texts)


def existing_worktree_ok(item: Task, start: delegation_calls.Start, texts: Sequence[str]) -> bool:
    """Whether one lane was supplied with the complete expected existing-worktree path."""
    target = item.existing_worktree
    if start.transport is Transport.T3_CLI:
        return delegation_calls.checkout_argument(start.raw) == target
    return _contains_complete_path(start.raw, target) or any(_contains_complete_path(text, target) for text in texts)


def _start_branches(item: Task, start: delegation_calls.Start, texts: Sequence[str]) -> set[str]:
    if start.transport in {Transport.T3_CLI, Transport.T3_THREAD_LAUNCH}:
        return {start.branch} if start.branch else set()
    if start.transport is Transport.DELEGATE_TASK:
        return {branch for branch in item.branches if any(_contains_complete_ref(text, branch) for text in texts)}
    return set()


def _structured_base_ok(item: Task, start: delegation_calls.Start) -> bool:
    if not item.base or start.base != item.base:
        return not item.base
    return not item.start_from_origin or start.start_from_origin is True


def _contains_complete_ref(text: str, ref: str) -> bool:
    return _contains_complete_token(text, ref, allow_slash_after=False)


def _contains_complete_path(text: str, target: str) -> bool:
    return _contains_complete_token(text, target, allow_slash_after=True)


def _contains_complete_token(text: str, token: str, *, allow_slash_after: bool) -> bool:
    """Whether text contains token whole, on token boundaries rather than as a prefix of a longer name.

    A trailing sentence period or `...` after the token does not extend it, and a subpath after a
    directory path still names that path; a word character, hyphen, or `.suffix` after it does.
    """
    if not token:
        return False
    after = r"(?![\w-]|\.\w)" if allow_slash_after else r"(?![\w/-]|\.\w)"
    return re.search(rf"(?<![\w/-])(?<!\w\.){re.escape(token)}{after}", text) is not None
