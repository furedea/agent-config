"""Keep ADR IDs unique over time: against a base commit, a new ADR may not take an ID that was used and removed."""

import subprocess
from pathlib import Path

from adrcheck.document import adr_number
from adrcheck.references import Finding


class BaseUnreadableError(Exception):
    """git could not give the ADR history up to the base commit."""


def check(directory: Path, base: str) -> tuple[Finding, ...]:
    """Findings for each ADR file added since `base` that takes an ID which history up to `base` had used.

    An ID is used when a file at `base` has it or history up to `base` removed a file with it, so replacing an ADR by a
    file of another name with the same ID is a reuse too. A rename that keeps the ID is not an addition; one that
    changes the ID is. Removing an ADR is allowed, since its history stays in git.
    """
    _require_full_history(directory)
    used = _numbers(_git(directory, "ls-tree", "--name-only", "-z", base, "./")) | _numbers(
        _git(
            directory,
            "log",
            "-m",
            "--diff-filter=D",
            "--no-renames",
            "--relative",
            "-z",
            "--format=",
            "--name-only",
            base,
            "--",
            "./",
        )
    )
    return tuple(
        Finding(
            name,
            f"ID ADR-{number} was used by an ADR that is now removed or replaced; take a new ID, never reuse one "
            "(if this is the same ADR renamed, keep its file name while rewriting it, "
            "or rename it in a separate change)",
        )
        for name in _added_since(directory, base)
        if (number := adr_number(name)) in used
    )


def _added_since(directory: Path, base: str) -> list[str]:
    """File names added in the working tree since `base`; a rename counts when it changes the ID."""
    fields = _git(directory, "diff", "--name-status", "--find-renames", "--relative", "-z", base, "--", "./").split(
        "\0"
    )
    names = []
    index = 0
    while index < len(fields) - 1:
        status = fields[index]
        width = 3 if status[:1] in "RC" else 2
        paths = fields[index + 1 : index + width]
        if status == "A" or (width == 3 and adr_number(paths[0]) != adr_number(paths[1])):
            names.append(paths[-1])
        index += width
    untracked = _git(directory, "ls-files", "--others", "--exclude-standard", "-z", "--", "./").split("\0")
    return [*names, *(name for name in untracked if adr_number(name) is not None)]


def _require_full_history(directory: Path) -> None:
    if _git(directory, "rev-parse", "--is-shallow-repository").strip() == "true":
        raise BaseUnreadableError(
            "the clone is shallow, so the history of removed ADR IDs is incomplete; fetch it fully"
        )


def _numbers(listing: str) -> frozenset[str]:
    return frozenset(number for name in listing.split("\0") if (number := adr_number(name)) is not None)


def _git(directory: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(directory), *arguments],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise BaseUnreadableError(result.stderr.strip() or f"git {arguments[0]} failed")
    return result.stdout
