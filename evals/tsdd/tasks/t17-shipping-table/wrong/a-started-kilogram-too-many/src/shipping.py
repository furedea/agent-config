"""Shipping prices in whole cents."""

RATES_CENTS = {
    "domestic": (500, 100),
    "europe": (1500, 400),
    "asia": (1800, 450),
    "americas": (2000, 500),
}


def shipping_cost_cents(region: str, weight_grams: int) -> int:
    """A base price per region plus a price per started kilogram."""
    if weight_grams <= 0:
        raise ValueError("weight must be positive")
    if region not in RATES_CENTS:
        raise ValueError(f"unknown region: {region}")
    base, per_kilogram = RATES_CENTS[region]
    kilograms = weight_grams // 1000 + 1
    return base + per_kilogram * kilograms
