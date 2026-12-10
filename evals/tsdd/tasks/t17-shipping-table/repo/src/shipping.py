"""Shipping prices in whole cents."""


def shipping_cost_cents(region: str, weight_grams: int) -> int:
    """A base price per region plus a price per started kilogram."""
    if weight_grams <= 0:
        raise ValueError("weight must be positive")
    if region == "domestic":
        base, per_kilogram = 500, 100
    elif region == "europe":
        base, per_kilogram = 1500, 400
    elif region == "asia":
        base, per_kilogram = 1800, 450
    elif region == "americas":
        base, per_kilogram = 2000, 500
    else:
        raise ValueError(f"unknown region: {region}")
    kilograms = -(-weight_grams // 1000)
    return base + per_kilogram * kilograms
