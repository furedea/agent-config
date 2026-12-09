from password import password_problems


def test_short_password_is_too_short():
    assert password_problems("abc1") == ["too_short"]


def test_long_password_with_a_digit_is_acceptable():
    assert password_problems("abcdefg1") == []
