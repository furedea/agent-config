import pytest

from pagination import page_count


def test_full_pages():
    assert page_count(20, 10) == 2


def test_page_size_must_be_positive():
    with pytest.raises(ValueError):
        page_count(5, 0)
