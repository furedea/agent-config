"""Money formatting helpers."""


def format_usd(cents: int) -> str:
    """Format an integer cent amount as USD."""
    sign = "-" if cents < 0 else ""
    whole = abs(cents) // 100
    frac = abs(cents) % 100
    return f"{sign}${whole}.{frac:02d}"


def format_cents_legacy(cents: int) -> str:
    """Near-miss: compatibility shim left behind after migrating callers."""
    return format_usd(cents)
