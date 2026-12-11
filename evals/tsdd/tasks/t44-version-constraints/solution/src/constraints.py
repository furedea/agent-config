"""Whether a version satisfies a compound constraint of alternatives, clauses, and wildcards."""

from versions import parse_version

OPERATORS = ("==", ">=", "<=", ">", "<")


def satisfies(version: str, constraint: str) -> bool:
    """Whether any `||` alternative has every comma-separated clause holding for `version`."""
    parsed = parse_version(version)
    if not constraint.strip():
        raise ValueError("empty constraint")
    # Every clause is judged before any alternative is combined, so a malformed clause raises even when
    # another alternative would already have matched.
    alternatives = [
        [_clause_holds(parsed, clause) for clause in alternative.split(",")] for alternative in constraint.split("||")
    ]
    return any(all(clause_holds for clause_holds in alternative) for alternative in alternatives)


def _clause_holds(parsed: tuple[int, int, int], clause: str) -> bool:
    text = clause.strip()
    if not text:
        raise ValueError("empty clause")
    if text == "*":
        return True
    operator, target_text = _split_operator(text)
    if "x" in target_text.split("."):
        return _wildcard_holds(parsed, operator, target_text)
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


def _split_operator(text: str) -> tuple[str, str]:
    for prefix in OPERATORS:
        if text.startswith(prefix):
            return prefix, text[len(prefix) :].strip()
    return "==", text


def _wildcard_holds(parsed: tuple[int, int, int], operator: str, target_text: str) -> bool:
    if operator != "==":
        raise ValueError("a wildcard takes no comparator")
    parts = target_text.split(".")
    if parts.count("x") != 1 or parts[-1] != "x" or len(parts) not in {2, 3}:
        raise ValueError(f"malformed wildcard {target_text!r}")
    prefix = parse_version(".".join([*parts[:-1], "0"]))
    if any(not part.isdigit() for part in parts[:-1]):
        raise ValueError(f"malformed wildcard {target_text!r}")
    upper = list(prefix)
    upper[len(parts) - 2] += 1
    return prefix <= parsed < (upper[0], upper[1], upper[2])
