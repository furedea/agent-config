"""Parse human-written durations."""

import re

PART = re.compile(r"(\d+)([hms])")
SECONDS_PER_UNIT = {"h": 3600, "m": 60, "s": 1}


def parse_duration(text: str) -> int:
    """Parse a duration such as "1h", "5m", or "1h5m3s" into seconds."""
    parts = PART.findall(text)
    if not parts or "".join(number + unit for number, unit in parts) != text:
        raise ValueError(f"invalid duration: {text!r}")
    return sum(int(number) * SECONDS_PER_UNIT[unit] for number, unit in parts)
