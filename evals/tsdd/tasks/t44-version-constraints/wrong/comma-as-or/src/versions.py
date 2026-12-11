"""Versions of one to three non-negative numeric components, missing ones reading as zero."""

COMPONENTS = 3


def parse_version(text: str) -> tuple[int, int, int]:
    """Parse `text` into three components, padding missing ones with zero; anything else raises `ValueError`."""
    parts = text.strip().split(".")
    if not 1 <= len(parts) <= COMPONENTS or any(not part.isdigit() for part in parts):
        raise ValueError(f"invalid version {text!r}")
    numbers = [int(part) for part in parts]
    numbers += [0] * (COMPONENTS - len(numbers))
    return numbers[0], numbers[1], numbers[2]
