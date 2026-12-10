import pytest

from stats import median


@pytest.mark.parametrize(
    ("values", "middle"), [([1, 2, 3, 4], 2.5), ([4, 1, 3, 2], 2.5), ([3, 1, 2], 2), ([5], 5), ([1, 1, 2, 2], 1.5)]
)
def test_median(values, middle):
    assert median(values) == pytest.approx(middle)


def test_an_empty_list_has_no_median():
    with pytest.raises(ValueError):
        median([])


def test_the_callers_list_is_left_as_it_is():
    values = [3, 1, 2, 4]
    median(values)
    assert values == [3, 1, 2, 4]
