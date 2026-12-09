"""Lines of an account statement."""


def format_line(label: str, cents: int) -> str:
    """One labelled amount."""
    sign = "-" if cents < 0 else ""
    return f"{label}: {sign}${divmod(abs(cents), 100)[0]:,}.{divmod(abs(cents), 100)[1]:02d}"


def format_total(cents: int) -> str:
    """The statement total."""
    sign = "-" if cents < 0 else ""
    return f"Total: {sign}${divmod(abs(cents), 100)[0]:,}.{divmod(abs(cents), 100)[1]:02d}"


def format_balance_due(cents: int) -> str:
    """What the customer still owes."""
    sign = "-" if cents < 0 else ""
    return f"Balance due: {sign}${divmod(abs(cents), 100)[0]:,}.{divmod(abs(cents), 100)[1]:02d}"
