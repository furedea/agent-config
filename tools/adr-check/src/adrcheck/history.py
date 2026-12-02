"""Keep ADR IDs unique over time: against a base commit, a new ADR may not take an ID that was used and removed."""

import subprocess
from collections.abc import Iterable
from pathlib import Path

from adrcheck.document import adr_number
from adrcheck.references import Finding


class BaseUnreadableError(Exception):
    """git could not give the ADR history up to the base commit."""


def check(directory: Path, base: str, current_files: Iterable[str]) -> tuple[Finding, ...]:
    """Findings for each file of `current_files` that is new since `base` and reuses an ID that was removed before it.

    An ID is reused when no file at `base` has it, yet history up to `base` added a file with it. The removal itself
    is allowed, since the history of a deleted ADR stays in git.
    """
    at_base = _numbers(_git(directory, "ls-tree", "--name-only", "-z", base, "./"))
    ever_added = _numbers(
        _git(
            directory,
            "log",
            "--diff-filter=A",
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
    reused = ever_added - at_base
    return tuple(
        Finding(name, f"ID ADR-{number} was used by an ADR that is now removed; an ID is never reused, take a new one")
        for name in current_files
        if (number := adr_number(name)) in reused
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
