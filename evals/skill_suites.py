"""Select the Trigger and Process eval suites a change touches, by the skill it changes.

A skill `agents/skills/<skill>/` maps to the suites `evals/<skill with hyphens as underscores>_trigger` and
`..._process`, but only when that suite's `tasks/` directory exists; `agents/AGENTS.md` maps to
`evals/agents_md_process`. Bare suites such as `evals/tsdd` and `evals/delegation` are not Trigger/Process
suites and are never selected here. A changed skill with no suite selects nothing, so callers can skip safely.

Usage: git diff --name-only BASE HEAD | python -m evals.skill_suites [--base BASE] [--head HEAD]
"""

import argparse
import subprocess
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


def frontmatter_of(text: str) -> str:
    """The leading `---` block of `text`, including its delimiters, or the empty string when absent."""
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return ""
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            return "".join(lines[: index + 1])
    return ""


def body_of(text: str) -> str:
    """The content after the closing `---` frontmatter line, or all of `text` when frontmatter is absent."""
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return text
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            return "".join(lines[index + 1 :])
    return text


def main(arguments: Sequence[str]) -> int:
    """Print the suites the changed files named as arguments (or on stdin, one per line) select, one per line."""
    parser = argparse.ArgumentParser(prog="python -m evals.skill_suites")
    parser.add_argument("--base", help="base revision for frontmatter comparison")
    parser.add_argument("--head", help="head revision for frontmatter comparison")
    parser.add_argument("paths", nargs="*", help="changed paths; read from stdin when omitted")
    options = parser.parse_args(arguments)
    paths = [path for path in options.paths if path] or [line.strip() for line in sys.stdin if line.strip()]
    suites = suites_for_paths(paths, EVALS_ROOT)
    if options.base and options.head:
        omitted = _omitted_suites(paths, options.base, options.head)
        suites = tuple(suite for suite in suites if suite not in omitted)
    for suite in suites:
        print(suite)
    return 0


def _omitted_suites(paths: Sequence[str], base: str, head: str) -> set[str]:
    """Trigger/Process suites whose changed skill left the compared SKILL.md part identical between revisions."""
    changed = {path.strip() for path in paths if path.strip()}
    omitted: set[str] = set()
    for skill in dict.fromkeys(skill for path in paths if (skill := _skill_of_path(path))):
        prefix = f"{SKILLS_ROOT}/{skill}/"
        suite_prefix = skill.replace("-", "_")
        trigger, process = f"{suite_prefix}_trigger", f"{suite_prefix}_process"
        skill_md = f"{prefix}SKILL.md"
        if skill_md not in changed:
            omitted.add(trigger)
            continue
        base_text = _git_show(base, skill_md)
        head_text = _git_show(head, skill_md)
        if base_text is None or head_text is None:
            continue
        if frontmatter_of(base_text) == frontmatter_of(head_text):
            omitted.add(trigger)
        only_skill_md = {path for path in changed if path.startswith(prefix)} == {skill_md}
        if only_skill_md and body_of(base_text) == body_of(head_text):
            omitted.add(process)
    return omitted


def _skill_of_path(path: str) -> str | None:
    parts = Path(path.strip()).parts
    if len(parts) >= 3 and "/".join(parts[:2]) == SKILLS_ROOT:
        return parts[2]
    return None


def _git_show(ref: str, path: str) -> str | None:
    result = subprocess.run(["git", "show", f"{ref}:{path}"], capture_output=True, text=True, check=False)
    return result.stdout if result.returncode == 0 else None


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
