"""Trees of planted inputs: directories that a `.fixtures` marker declares to hold fixtures, not repository code."""

from pathlib import Path, PurePosixPath

# Formatter and linter fixtures are wrong on purpose and belong to no language project, so a test selection would
# demand a project marker for them and a model review would report what they are for. The marker is an explicit
# declaration: a directory merely named `fixtures` may hold code a project builds.
MARKER = ".fixtures"


def in_fixture_tree(root: Path, path: str) -> bool:
    """Whether the repository-relative POSIX `path` lies below a directory of `root` that holds the marker."""
    return any((root / directory / MARKER).is_file() for directory in PurePosixPath(path).parents)
