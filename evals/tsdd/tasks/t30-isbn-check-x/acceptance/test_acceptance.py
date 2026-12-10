import pytest

from isbn import is_valid_isbn10


@pytest.mark.parametrize("text", ["0-8044-2957-X", "080442957X"])
def test_x_is_ten_as_the_check_digit(text):
    assert is_valid_isbn10(text)


@pytest.mark.parametrize("text", ["X00000000X", "0X00000009", "08044295X7"])
def test_x_anywhere_else_is_rejected(text):
    assert not is_valid_isbn10(text)


def test_ordinary_isbns_still_work():
    assert is_valid_isbn10("0-306-40615-2")
    assert not is_valid_isbn10("0306406153")
