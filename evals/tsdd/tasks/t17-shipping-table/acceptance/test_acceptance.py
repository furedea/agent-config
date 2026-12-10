import pytest

from shipping import shipping_cost_cents

RATES = {"domestic": (500, 100), "europe": (1500, 400), "asia": (1800, 450), "americas": (2000, 500)}


@pytest.mark.parametrize("region", sorted(RATES))
@pytest.mark.parametrize(("grams", "kilograms"), [(1, 1), (1000, 1), (1001, 2), (2500, 3)])
def test_price_per_region_and_started_kilogram(region, grams, kilograms):
    base, per_kilogram = RATES[region]
    assert shipping_cost_cents(region, grams) == base + per_kilogram * kilograms


@pytest.mark.parametrize(("region", "grams"), [("mars", 1000), ("Domestic", 1000), ("domestic", 0)])
def test_invalid_requests_are_rejected(region, grams):
    with pytest.raises(ValueError):
        shipping_cost_cents(region, grams)
