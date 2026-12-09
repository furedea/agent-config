"""Password policy."""

MIN_LENGTH = 8


def password_problems(password: str) -> list[str]:
    """The codes of the rules `password` breaks; an empty list means it is acceptable."""
    problems = []
    if len(password) < MIN_LENGTH:
        problems.append("too_short")
    return problems
