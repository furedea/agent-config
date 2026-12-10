import pytest

from batching import chunk


def test_even_batches():
    assert chunk([1, 2, 3, 4], 2) == [[1, 2], [3, 4]]


def test_size_zero_is_rejected():
    with pytest.raises(ValueError):
        chunk([1], 0)
