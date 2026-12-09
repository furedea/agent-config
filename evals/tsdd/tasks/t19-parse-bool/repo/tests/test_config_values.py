import pytest

from config_values import parse_bool


def test_true_and_false():
    assert parse_bool("true") is True
    assert parse_bool("false") is False


def test_other_text_is_rejected():
    with pytest.raises(ValueError):
        parse_bool("maybe")
