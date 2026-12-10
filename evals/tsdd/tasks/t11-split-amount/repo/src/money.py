"""Money arithmetic in whole cents."""


def split_amount(total_cents: int, parts: int) -> list[int]:
    """Split `total_cents` into `parts` shares of whole cents."""
    if parts <= 0:
        raise ValueError("parts must be positive")
    share = total_cents // parts
    return [share] * parts
