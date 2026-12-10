from isbn import is_valid_isbn10


def test_a_valid_isbn():
    assert is_valid_isbn10("0-306-40615-2")


def test_a_wrong_check_digit():
    assert not is_valid_isbn10("0306406153")
