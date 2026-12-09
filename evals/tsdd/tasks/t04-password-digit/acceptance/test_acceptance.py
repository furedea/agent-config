import pytest

from password import password_problems


@pytest.mark.parametrize("password", ["abcdefgh", "abcdefg!", "ABCDEFGH  "])
def test_a_password_without_digits_is_reported(password):
    assert set(password_problems(password)) == {"no_digit"}


@pytest.mark.parametrize("password", ["abcdefg1", "0abcdefg", "abc9defg"])
def test_a_digit_anywhere_satisfies_the_rule(password):
    assert password_problems(password) == []


def test_every_broken_rule_is_reported():
    assert set(password_problems("abc")) == {"too_short", "no_digit"}
