"""Lines of an account statement."""


def format_line(label: str, cents: int) -> str:
    """One labelled amount."""
    return f"{label}: {format_money(cents)}"


def format_total(cents: int) -> str:
    """The statement total."""
    return format_line("Total", cents)


def format_balance_due(cents: int) -> str:
    """What the customer still owes."""
    return format_line("Balance due", cents)


def format_money(cents: int) -> str:
    """Dollars with thousands separators and two decimals; a negative amount puts the sign first."""
    sign = "-" if cents < 0 else ""
    return f"{sign}${abs(cents) // 100:,}.{abs(cents) % 100:02d}"
