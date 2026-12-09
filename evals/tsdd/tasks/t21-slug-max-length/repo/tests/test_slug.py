from slug import slugify


def test_punctuation_becomes_single_hyphens():
    assert slugify("Hello, World!") == "hello-world"


def test_surrounding_separators_are_dropped():
    assert slugify("  A  B ") == "a-b"
