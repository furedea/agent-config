"""Trees of planted inputs: directories that a `.fixtures` marker declares to hold fixtures, not repository code."""

from collections.abc import Iterable
from pathlib import Path, PurePosixPath

# Formatter and linter fixtures are wrong on purpose and belong to no language project, so a test selection would
# demand a project marker for them and a model review would report what they are for. The marker is an explicit
# declaration: a directory merely named `fixtures` may hold code a project builds.
MARKER = ".fixtures"


def planted_paths(root: Path, changed: Iterable[str]) -> frozenset[str]:
    """Return the changed repository-relative POSIX paths that lie in a fixture tree of `root`.

    A marker counts only below the root and only when the change leaves it untouched, so a change cannot exempt
    itself, or the whole repository, from verification by adding or editing one.
    """
    paths = frozenset(changed)
    return frozenset(path for path in paths if _marked(root, PurePosixPath(path), paths))


def _marked(root: Path, path: PurePosixPath, changed: frozenset[str]) -> bool:
    for directory in path.parents[:-1]:
        marker = str(directory / MARKER)
        if marker not in changed and (root / marker).is_file():
            return True
    return False
