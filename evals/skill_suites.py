"""Select the Trigger and Process eval suites a change touches, by the skill it changes.

A skill `agents/skills/<skill>/` maps to the suites `evals/<skill with hyphens as underscores>_trigger` and
`..._process`, but only when that suite's `tasks/` directory exists; `agents/AGENTS.md` maps to
`evals/agents_md_process`. Bare suites such as `evals/tsdd` and `evals/delegation` are not Trigger/Process
suites and are never selected here. A changed skill with no suite selects nothing, so callers can skip safely.

Usage: git diff --name-only BASE HEAD | python -m evals.skill_suites
"""

import sys
from collections.abc import Iterable, Sequence
from pathlib import Path

EVALS_ROOT = Path(__file__).resolve().parent
SKILLS_ROOT = "agents/skills"
GLOBAL_INSTRUCTIONS = "agents/AGENTS.md"
AGENTS_MD_SUITE = "agents_md_process"
SUITE_SUFFIXES = ("_trigger", "_process")


def suites_for_paths(paths: Iterable[str], evals_root: Path) -> tuple[str, ...]:
    """The existing Trigger/Process suites for the changed paths, in first-seen order without duplicates."""
    return tuple(dict.fromkeys(suite for path in paths for suite in _existing_candidates(path, evals_root)))


def _existing_candidates(path: str, evals_root: Path) -> tuple[str, ...]:
    """The suites a changed path selects that actually exist under `evals_root`."""
    return tuple(suite for suite in _candidates(path) if (evals_root / suite / "tasks").is_dir())


def discover_suites(evals_root: Path) -> tuple[str, ...]:
    """Every Trigger/Process suite under `evals_root`, in name order: a directory with `tasks/` and a suite suffix."""
    suites = [
        directory.name
        for directory in evals_root.iterdir()
        if directory.is_dir() and directory.name.endswith(SUITE_SUFFIXES) and (directory / "tasks").is_dir()
    ]
    return tuple(sorted(suites))


def _candidates(path: str) -> tuple[str, ...]:
    """The suite names a changed path could select, whether or not they exist."""
    normalized = path.strip()
    if normalized == GLOBAL_INSTRUCTIONS:
        return (AGENTS_MD_SUITE,)
    parts = Path(normalized).parts
    if len(parts) >= 3 and "/".join(parts[:2]) == SKILLS_ROOT:
        prefix = parts[2].replace("-", "_")
        return tuple(f"{prefix}{suffix}" for suffix in SUITE_SUFFIXES)
    return ()


def main(arguments: Sequence[str]) -> int:
    """Print the suites the changed files named as arguments (or on stdin, one per line) select, one per line."""
    paths = list(arguments) or [line.strip() for line in sys.stdin]
    for suite in suites_for_paths([path for path in paths if path], EVALS_ROOT):
        print(suite)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
