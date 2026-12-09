#!/usr/bin/env -S python3 -IB
"""PostToolUse hook of an eval run: append the content hash of every workspace file after a tool call.

The run sets `EVAL_WORKSPACE` and `EVAL_SNAPSHOT_LOG`. Grading compares the recorded states, so it sees an edit
whichever tool made it (Write, Edit, or a shell redirection). Standard library only: the hook runs in the child
session, outside this repository's environment.
"""

import hashlib
import json
import os
import sys
from pathlib import Path

IGNORED_DIRECTORIES = frozenset({".git", ".claude", "__pycache__", ".pytest_cache", ".hypothesis", ".venv"})


def main() -> int:
    """Record the workspace state for the tool call named on stdin."""
    payload = json.load(sys.stdin)
    record = {
        "tool_use_id": payload.get("tool_use_id", ""),
        "files": file_hashes(Path(os.environ["EVAL_WORKSPACE"])),
    }
    with Path(os.environ["EVAL_SNAPSHOT_LOG"]).open("a", encoding="utf-8") as log:
        log.write(json.dumps(record) + "\n")
    return 0


def file_hashes(root: Path) -> dict[str, str]:
    """Map each file below `root`, as a POSIX path relative to it, to the SHA-256 of its content."""
    hashes: dict[str, str] = {}
    for directory, subdirectories, files in os.walk(root):
        subdirectories[:] = sorted(name for name in subdirectories if name not in IGNORED_DIRECTORIES)
        for name in sorted(files):
            path = Path(directory) / name
            hashes[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


if __name__ == "__main__":
    sys.exit(main())
