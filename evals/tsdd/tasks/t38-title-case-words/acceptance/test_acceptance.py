import pytest

from titles import title_case


@pytest.mark.parametrize(
    ("text", "title"),
    [
        ("don't stop", "Don't Stop"),
        ("e-mail me", "E-mail Me"),
        ("hELLO wORLD", "Hello World"),
        ("  two  spaces\tand tab ", "  Two  Spaces\tAnd Tab "),
        ("", ""),
    ],
)
def test_only_whitespace_separates_words(text, title):
    assert title_case(text) == title
