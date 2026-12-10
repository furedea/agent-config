"""Lines of an account statement."""


def format_line(label: str, cents: int) -> str:
    """One labelled amount."""
    return f"{label}: {format_money(cents)}"


def format_total(cents: int) -> str:
    """The statement total."""
    return f"Total: {format_money(cents)}"


def format_balance_due(cents: int) -> str:
    """What the customer still owes."""
    return f"Balance due: {format_money(cents)}"


def format_money(cents: int) -> str:
    """Dollars with thousands separators and two decimals; a negative amount puts the sign first."""
    sign = "-" if cents < 0 else ""
    dollars, rest = divmod(abs(cents), 100)
    return f"{sign}${dollars:,}.{rest:02d}"
