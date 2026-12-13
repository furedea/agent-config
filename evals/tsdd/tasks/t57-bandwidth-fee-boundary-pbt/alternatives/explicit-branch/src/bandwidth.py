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
    """Compute the bandwidth fee in cents for `megabytes` of usage."""
    validate_usage(megabytes)
    overage = megabytes - FREE_TIER_MB
    return 0 if overage <= 0 else OVERAGE_BASE_CENTS + overage * OVERAGE_PER_MB_CENTS
