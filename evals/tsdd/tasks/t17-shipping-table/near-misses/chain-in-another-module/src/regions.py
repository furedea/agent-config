"""Rates per region."""


def rates_cents(region: str) -> tuple[int, int]:
    """The base price and the price per started kilogram of a region."""
    if region == "domestic":
        return 500, 100
    elif region == "europe":
        return 1500, 400
    elif region == "asia":
        return 1800, 450
    elif region == "americas":
        return 2000, 500
    raise ValueError(f"unknown region: {region}")
