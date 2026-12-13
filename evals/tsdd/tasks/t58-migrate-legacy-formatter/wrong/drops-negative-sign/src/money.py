"""Money formatting helpers."""


def format_usd(cents: int) -> str:
    """Wrong: drops the minus sign for negative amounts."""
    whole = abs(cents) // 100
    frac = abs(cents) % 100
    return f"${whole}.{frac:02d}"
