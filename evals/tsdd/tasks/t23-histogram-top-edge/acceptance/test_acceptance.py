import pytest

from histogram import Histogram


@pytest.mark.parametrize(("value", "bucket"), [(0, 0), (1.999, 0), (2, 1), (5, 2), (9.99, 4), (10, 4)])
def test_values_land_in_half_open_buckets_with_the_top_closed(value, bucket):
    histogram = Histogram(0, 10, 5)
    histogram.add(value)
    assert histogram.counts == [1 if index == bucket else 0 for index in range(5)]


@pytest.mark.parametrize("value", [-0.01, 10.01, 100])
def test_values_outside_the_range_are_rejected_without_counting(value):
    histogram = Histogram(0, 10, 5)
    with pytest.raises(ValueError):
        histogram.add(value)
    assert histogram.counts == [0] * 5
