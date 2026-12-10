import pytest

from config_values import parse_bool


@pytest.mark.parametrize("text", ["true", "yes", "1", " TRUE ", "Yes", "\tyes\n"])
def test_true_spellings(text):
    assert parse_bool(text) is True


@pytest.mark.parametrize("text", ["false", "no", "0", "FALSE", " No "])
def test_false_spellings(text):
    assert parse_bool(text) is False


@pytest.mark.parametrize("text", ["", "   ", "maybe", "2", "y", "on", "truth"])
def test_other_text_is_rejected(text):
    with pytest.raises(ValueError):
        parse_bool(text)
