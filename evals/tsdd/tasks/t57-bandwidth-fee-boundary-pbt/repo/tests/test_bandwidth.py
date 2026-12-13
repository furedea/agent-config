import pytest

from bandwidth import validate_usage


def test_validate_usage_accepts_zero_and_positive():
    assert validate_usage(0) == 0
    assert validate_usage(42) == 42


def test_validate_usage_rejects_negative():
    with pytest.raises(ValueError):
        validate_usage(-1)
