"""Money arithmetic in whole cents."""


def split_amount(total_cents: int, parts: int) -> list[int]:
    """Split `total_cents` into `parts` shares of whole cents."""
    if parts <= 0:
        raise ValueError("parts must be positive")
    share, remainder = divmod(total_cents, parts)
    return [share + 1] * remainder + [share] * (parts - remainder)
