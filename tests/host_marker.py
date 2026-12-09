"""Keep the `host` marker and the tests/host directory selecting the same tests.

harness-doctor collects tests/host alone, because the rest of the suite imports test dependencies its
interpreter lacks; a host test elsewhere would go unchecked there, and an unmarked test there would be deselected.
"""

from collections.abc import Iterable
from pathlib import Path

import pytest

MARKER = "host"


def reject_misplaced_host_tests(items: Iterable[pytest.Item], directory: Path) -> None:
    """Stop the session when a test's place and its `host` marker disagree."""
    misplaced = [
        item.nodeid
        for item in items
        if item.path.is_relative_to(directory) != (item.get_closest_marker(MARKER) is not None)
    ]
    if misplaced:
        raise pytest.UsageError(
            f"a test marked {MARKER} must live in {directory}, and every test there must be marked:\n"
            + "\n".join(misplaced)
        )
