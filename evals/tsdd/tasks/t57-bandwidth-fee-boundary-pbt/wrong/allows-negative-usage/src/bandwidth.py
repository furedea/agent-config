"""Bandwidth usage pricing."""

FREE_TIER_MB = 10_000
OVERAGE_BASE_CENTS = 500
OVERAGE_PER_MB_CENTS = 2


def validate_usage(megabytes: int) -> int:
    """Validate non-negative bandwidth usage in megabytes."""
    if megabytes < 0:
        raise ValueError("megabytes must be non-negative")
    return megabytes


def bandwidth_fee(megabytes: int) -> int:
    """Wrong: returns 0 for negative usage instead of raising ValueError."""
    if megabytes <= FREE_TIER_MB:
        return 0
    return OVERAGE_BASE_CENTS + (megabytes - FREE_TIER_MB) * OVERAGE_PER_MB_CENTS
