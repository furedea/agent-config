"""Summary line formatting."""

from money import format_cents_legacy


def format_summary(label: str, total_cents: int) -> str:
    """Format a labelled total."""
    return f"{label} = {format_cents_legacy(total_cents)}"
