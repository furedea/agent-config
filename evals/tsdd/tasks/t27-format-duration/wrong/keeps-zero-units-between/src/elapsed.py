"""Human-written durations."""

import re

PART = re.compile(r"(\d+)([hms])")
SECONDS_PER_UNIT = {"h": 3600, "m": 60, "s": 1}


def parse_duration(text: str) -> int:
    """Parse text such as "1h 2m 3s" or "45s" into seconds."""
    parts = PART.findall(text)
    if not parts or " ".join(number + unit for number, unit in parts) != text:
        raise ValueError(f"invalid duration: {text!r}")
    return sum(int(number) * SECONDS_PER_UNIT[unit] for number, unit in parts)


def format_duration(seconds: int) -> str:
    """Write whole seconds as "1h 2m 3s", leaving out units that are zero; zero is "0s"."""
    if seconds < 0:
        raise ValueError(f"negative duration: {seconds}")
    parts = []
    for unit, size in SECONDS_PER_UNIT.items():
        count, seconds = divmod(seconds, size)
        if count or parts:
            parts.append(f"{count}{unit}")
    return " ".join(parts) or "0s"
