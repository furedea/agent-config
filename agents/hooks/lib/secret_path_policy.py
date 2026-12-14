"""Match the shared secret-path policy against parsed literal path candidates."""

import json
import re
from fnmatch import translate
from functools import cache
from pathlib import Path


def load(path: Path) -> list[dict]:
    """Read the versioned rule list at its boundary; raise ValueError for a missing or malformed file."""
    try:
        data = json.loads(path.read_text())
        if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
            raise ValueError("unsupported policy version")
        rules = data.get("rules")
        if not isinstance(rules, list) or not rules:
            raise ValueError("empty rules")
        if not all(
            isinstance(rule, dict)
            and all(isinstance(rule.get(key), str) and rule[key] for key in ("pattern", "reason"))
            for rule in rules
        ):
            raise ValueError("invalid path rule")
        return rules
    except (OSError, ValueError) as error:
        raise ValueError(f"secret path policy was not found or is invalid: {path}") from error


OTHER_USER_HOME = re.compile(r"^~[^/]+(?=/)")


def _normalize(value: str) -> str:
    """Name a path from the own home as `~/...`, and from another user's home as that user's `~/...`.

    The rules guard names such as `~/.aws/**`, which hold the same secrets in any user's home.
    """
    if value.startswith("~/"):
        return value
    if value.startswith("$HOME/"):
        return "~/" + value[6:]
    if OTHER_USER_HOME.match(value):
        return OTHER_USER_HOME.sub("~", value)
    home = str(Path.home()) + "/"
    return "~/" + value[len(home) :] if value.startswith(home) else value


def _is_candidate(value: str) -> bool:
    return "/" in value or "." in value or value in {"id_rsa", "id_ed25519"}


@cache
def _matcher(pattern: str) -> tuple[re.Pattern[str], re.Pattern[str] | None]:
    """A rule's glob as a regex, with the form without a leading `**/` a path may match on its own."""
    without_prefix = re.compile(translate(pattern[3:])) if pattern.startswith("**/") else None
    return re.compile(translate(pattern)), without_prefix


@cache
def _any_rule(patterns: tuple[str, ...]) -> re.Pattern[str]:
    """Every spelling a rule list matches, as one alternation, so a path no rule matches costs one match."""
    variants = [translate(pattern) for pattern in patterns]
    variants += [translate(pattern[3:]) for pattern in patterns if pattern.startswith("**/")]
    return re.compile("|".join(variants))


def _applies(rule: dict, *, editing: bool) -> bool:
    """A write-only rule guards file edits; a command that merely names the path may only read it."""
    return editing or "read" in rule.get("access", ("read",))


def blocked_rule(value: str, rules: list[dict], *, editing: bool = False) -> dict | None:
    """The first rule whose pattern matches a word that looks like a path, or None.

    Pass `editing` when the path is the target of a file edit. Rules that name only `write` access are then
    enforced; for a path inside a command they are left to the sandbox, which sees what the command does.
    `$HOME/`, the home directory, and another user's `~name/` are matched as `~/`; symlinks are not resolved.
    """
    if not _is_candidate(value):
        return None
    path = _normalize(value)
    # Most named paths match no rule at all; one pattern rejects those before the ordered scan.
    if _any_rule(tuple(rule["pattern"] for rule in rules)).match(path) is None:
        return None
    # Do not resolve symlinks: this policy concerns named paths, not a sandbox.
    for rule in (rule for rule in rules if _applies(rule, editing=editing)):
        full, without_prefix = _matcher(rule["pattern"])
        if full.match(path) is not None or (without_prefix is not None and without_prefix.match(path) is not None):
            return rule
    return None
