import pytest

from slug import slugify


@pytest.mark.parametrize(
    ("limit", "slug"),
    [
        (None, "hello-world-again"),
        (17, "hello-world-again"),
        (11, "hello-world"),
        (12, "hello-world"),
        (10, "hello"),
        (5, "hello"),
        (3, "hel"),
    ],
)
def test_long_slugs_keep_whole_words(limit, slug):
    assert slugify("Hello World Again", max_length=limit) == slug


def test_a_first_word_longer_than_the_limit_is_cut():
    assert slugify("Supercalifragilistic word", max_length=5) == "super"
