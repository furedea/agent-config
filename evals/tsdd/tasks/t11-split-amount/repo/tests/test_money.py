import pytest

from money import split_amount


def test_even_split():
    assert split_amount(900, 3) == [300, 300, 300]


def test_parts_must_be_positive():
    with pytest.raises(ValueError):
        split_amount(100, 0)
