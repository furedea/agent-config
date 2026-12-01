"""The paths agents must never write, declared once in rules/write_protected_paths.json.

Each provider's settings deny them natively where it has rules, `guard_file.py harness` denies them for
every provider, and the gh guard trusts a gh configuration directory only when it lies inside one.
"""

import json
import os
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

FILE_NAME = "write_protected_paths.json"
OVERRIDE_VARIABLE = "AGENT_WRITE_PROTECTED_PATHS"


class Purpose(Enum):
    """Why agents must not write a path, which decides how a refusal tells them to proceed."""

    # Files a harness reads: hooks, settings, instructions. They change in the agent-config source.
    HARNESS = "harness"
    # The gh configuration and token the host mints for agents. A write could add an alias or a socket.
    GH_CONFIG = "gh-config"


@dataclass(frozen=True, slots=True)
class ProtectedPath:
    """One declared path, home-expanded, and why it is protected."""

    path: Path
    purpose: Purpose

    def covers(self, target: Path) -> bool:
        """Whether a target lies inside, read as written or through its symlinks.

        Both readings are needed: an installed root holds links into the Nix store, and a link
        elsewhere can point into a root.
        """
        return lexical_path(target).is_relative_to(lexical_path(self.path)) or target.resolve().is_relative_to(
            self.path.resolve()
        )

    def holds(self, target: Path) -> bool:
        """Whether the target's real location, every symlink followed, lies inside the path as declared.

        A declared path that is itself a link holds nothing: writes land in its target, which no provider
        setting names.
        """
        return target.resolve().is_relative_to(lexical_path(self.path))


@dataclass(frozen=True, slots=True)
class WriteProtectedPaths:
    """Every declared path, never empty."""

    entries: tuple[ProtectedPath, ...]

    def covering(self, target: Path) -> ProtectedPath | None:
        """The first declared path a write to the target would land in, read either way."""
        return next((entry for entry in self.entries if entry.covers(target)), None)

    def hold(self, target: Path, purpose: Purpose) -> bool:
        """Whether the target's real location lies inside a path declared for the purpose."""
        return any(entry.purpose is purpose and entry.holds(target) for entry in self.entries)


def declaration(directory: Path) -> Path:
    """Where the declaration lives beside the hooks, overridable for tests."""
    return Path(os.environ.get(OVERRIDE_VARIABLE) or directory / "rules" / FILE_NAME).absolute()


def load(path: Path) -> WriteProtectedPaths:
    """Parse the declaration at the boundary.

    Raises:
        ValueError: The file is unreadable, has an unsupported version, is empty, or holds an entry
            without a path or with an unknown purpose.
    """
    try:
        data = json.loads(path.read_text())
        if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
            raise ValueError("unsupported version")
        entries = data.get("paths")
        if not isinstance(entries, list) or not entries:
            raise ValueError("no paths")
        return WriteProtectedPaths(tuple(_entry(entry) for entry in entries))
    except (OSError, ValueError, TypeError) as error:
        raise ValueError(f"invalid write protection policy: {path}") from error


def _entry(entry: object) -> ProtectedPath:
    if not isinstance(entry, dict) or not isinstance(entry.get("path"), str) or not entry["path"]:
        raise ValueError("entry without a path")
    return ProtectedPath(home_expanded(entry["path"]), Purpose(entry.get("purpose")))


def home_expanded(value: str) -> Path:
    """Expand a leading `~`; a `~user` whose home is unknown stays literal, so it matches no protected path."""
    try:
        return Path(value).expanduser()
    except RuntimeError:
        return Path(value)


def lexical_path(path: Path) -> Path:
    """The absolute path with `.` and `..` collapsed but symlinks kept, so a detour cannot leave a root unnoticed."""
    return Path(os.path.normpath(path.absolute()))
