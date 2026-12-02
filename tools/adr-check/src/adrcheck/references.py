"""Check that the ADR IDs of this repository named by `related` exist in one directory."""

from collections.abc import Mapping
from dataclasses import dataclass

REFERENCE_KEY = "related"

Shape = Mapping[str, list[str]]


@dataclass(frozen=True, slots=True)
class Finding:
    """One violation, tied to the ADR file it is reported against."""

    file_name: str
    message: str

    def __str__(self) -> str:
        return f"{self.file_name}: {self.message}"


def check(existing: frozenset[str], shapes: Mapping[str, Shape]) -> tuple[Finding, ...]:
    """Findings for `shapes`, the schema-valid front matter by file name.

    `existing` holds every ADR ID in the directory.

    Only IDs without a repository prefix are resolved; an ID of another repository is left alone.
    """
    return tuple(
        Finding(file_name, f"{REFERENCE_KEY} names {reference}, which does not exist in this directory")
        for file_name, shape in shapes.items()
        for reference in shape.get(REFERENCE_KEY, [])
        if "/" not in reference and reference not in existing
    )
