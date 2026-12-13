"""Summary line formatting."""

from money import format_usd as usd


def format_summary(label: str, total_cents: int) -> str:
    """Format a labelled total."""
    return f"{label} = {usd(total_cents)}"
