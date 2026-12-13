"""Receipt formatting."""

from money import format_usd as usd


def format_receipt(items: list[tuple[str, int]]) -> str:
    """Format line items and their total."""
    lines = [f"{name}: {usd(cents)}" for name, cents in items]
    total = sum(cents for _, cents in items)
    lines.append(f"Total: {usd(total)}")
    return "\n".join(lines)
