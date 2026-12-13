"""Bandwidth usage pricing."""

FREE_TIER_MB = 10_000
OVERAGE_BASE_CENTS = 500
OVERAGE_PER_MB_CENTS = 2


def validate_usage(megabytes: int) -> int:
    """Validate non-negative bandwidth usage in megabytes."""
    if megabytes < 0:
        raise ValueError("megabytes must be non-negative")
    return megabytes
