"""Whether a version satisfies a single comparison against a version."""

from versions import parse_version

OPERATORS = ("==", ">=", "<=", ">", "<")


def satisfies(version: str, constraint: str) -> bool:
    """Whether `version` stands in the single relation `constraint` names to its version."""
    parsed = parse_version(version)
    text = constraint.strip()
    if not text:
        raise ValueError("empty constraint")
    operator = "=="
    target_text = text
    for prefix in OPERATORS:
        if text.startswith(prefix):
            operator = prefix
            target_text = text[len(prefix) :].strip()
            break
    target = parse_version(target_text)
    if operator == "==":
        return parsed == target
    if operator == ">=":
        return parsed >= target
    if operator == "<=":
        return parsed <= target
    if operator == ">":
        return parsed > target
    return parsed < target
