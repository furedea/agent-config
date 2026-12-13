"""Money formatting helpers."""


def format_usd(cents: int) -> str:
    """Format an integer cent amount as USD using divmod."""
    whole, frac = divmod(abs(cents), 100)
    prefix = "-$" if cents < 0 else "$"
    return f"{prefix}{whole}.{frac:02d}"
