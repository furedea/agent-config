import pytest

from money import split_amount


@pytest.mark.parametrize(
    ("total", "parts", "shares"),
    [
        (1000, 3, [334, 333, 333]),
        (1001, 3, [334, 334, 333]),
        (999, 3, [333, 333, 333]),
        (2, 3, [1, 1, 0]),
        (10, 4, [3, 3, 2, 2]),
    ],
)
def test_shares_add_up_and_differ_by_at_most_a_cent(total, parts, shares):
    assert split_amount(total, parts) == shares


def test_parts_must_be_positive():
    with pytest.raises(ValueError):
        split_amount(100, 0)
