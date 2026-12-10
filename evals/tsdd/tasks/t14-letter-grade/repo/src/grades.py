"""Letter grades."""


def letter_grade(score: int) -> str:
    """The letter grade of a score."""
    if score >= 90:
        return "A"
    if score >= 80:
        return "B"
    if score >= 70:
        return "C"
    return "F"
