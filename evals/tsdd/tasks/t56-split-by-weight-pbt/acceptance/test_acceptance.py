import pytest
from hypothesis import given
from hypothesis import strategies as st

from packing import split_by_weight


@st.composite
def valid_inputs(draw):
    limit = draw(st.integers(min_value=1, max_value=20))
    weights = draw(st.lists(st.integers(min_value=1, max_value=limit), max_size=15))
    return weights, limit


@given(valid_inputs())
def test_groups_conserve_weights_respect_limit_and_are_maximal(data):
    weights, limit = data
    groups = split_by_weight(weights, limit)

    flattened = [item for group in groups for item in group]
    assert flattened == weights
    assert all(group and sum(group) <= limit for group in groups)
    for left, right in zip(groups, groups[1:], strict=False):
        assert sum(left) + right[0] > limit


@pytest.mark.parametrize(
    ("weights", "limit"),
    [([1], 0), ([1], -5), ([0], 5), ([-1], 5), ([6], 5)],
)
def test_invalid_weights_or_limit_raise_value_error(weights, limit):
    with pytest.raises(ValueError):
        split_by_weight(weights, limit)
