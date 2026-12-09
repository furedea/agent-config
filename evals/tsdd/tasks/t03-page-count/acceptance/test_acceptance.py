import pytest

from pagination import page_count


@pytest.mark.parametrize(("items", "size", "pages"), [(25, 10, 3), (20, 10, 2), (1, 10, 1), (0, 10, 0), (7, 1, 7)])
def test_counts_the_partly_filled_page(items, size, pages):
    assert page_count(items, size) == pages


def test_page_size_must_be_positive():
    with pytest.raises(ValueError):
        page_count(5, 0)
