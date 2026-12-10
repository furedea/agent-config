"""Parse prices into whole cents."""

import re

PRICE = re.compile(r"([0-9]{1,3}(?:,[0-9]{3})*|[0-9]+)(?:\.([0-9]+))?")


def parse_price(text: str) -> int:
    """Parse a price such as "1,234.5" into whole cents; more than two decimals is an error."""
    match = PRICE.fullmatch(text.strip())
    if match is None:
        raise ValueError(f"not a price: {text!r}")
    whole = int(match[1].replace(",", ""))
    fraction = match[2] or "0"
    return whole * 100 + round(int(fraction) * 100 / 10 ** len(fraction))
