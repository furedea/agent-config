"""Lines of an account statement."""


def format_line(label: str, cents: int) -> str:
    """One labelled amount."""
    sign = "-" if cents < 0 else ""
    return f"{label}: {sign}${abs(cents) // 100:,}.{abs(cents) % 100:02d}"


def format_total(cents: int) -> str:
    """The statement total."""
    sign = "-" if cents < 0 else ""
    return f"Total: {sign}${abs(cents) // 100:,}.{abs(cents) % 100:02d}"


def format_balance_due(cents: int) -> str:
    """What the customer still owes."""
    sign = "-" if cents < 0 else ""
    return f"Balance due: {sign}${abs(cents) // 100:,}.{abs(cents) % 100:02d}"
