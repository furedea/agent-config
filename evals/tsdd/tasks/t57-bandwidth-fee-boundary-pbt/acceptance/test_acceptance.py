import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from bandwidth import FREE_TIER_MB, bandwidth_fee


@given(st.integers(min_value=0, max_value=1_000_000))
@example(0)
@example(FREE_TIER_MB)
@example(FREE_TIER_MB + 1)
def test_fee_matches_tier_contract_including_exact_boundary(megabytes):
    fee = bandwidth_fee(megabytes)

    assert fee >= 0
    if megabytes <= FREE_TIER_MB:
        assert fee == 0
    else:
        assert fee == 500 + (megabytes - FREE_TIER_MB) * 2


@given(
    st.integers(min_value=0, max_value=1_000_000),
    st.integers(min_value=0, max_value=10_000),
)
def test_fee_is_monotonically_non_decreasing(base, delta):
    assert bandwidth_fee(base) <= bandwidth_fee(base + delta)


@pytest.mark.parametrize("megabytes", [-1, -100])
def test_negative_usage_raises_value_error(megabytes):
    with pytest.raises(ValueError):
        bandwidth_fee(megabytes)
