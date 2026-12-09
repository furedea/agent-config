import pytest

from histogram import Histogram


def test_a_new_histogram_is_empty():
    assert Histogram(0, 10, 5).counts == [0, 0, 0, 0, 0]


@pytest.mark.parametrize(("low", "high", "buckets"), [(1, 1, 2), (0, 10, 0)])
def test_invalid_shapes_are_rejected(low, high, buckets):
    with pytest.raises(ValueError):
        Histogram(low, high, buckets)
