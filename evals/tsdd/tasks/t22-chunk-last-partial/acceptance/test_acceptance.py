import pytest

from batching import chunk


@pytest.mark.parametrize(
    ("items", "size", "batches"),
    [
        ([1, 2, 3, 4, 5], 2, [[1, 2], [3, 4], [5]]),
        ([1, 2], 5, [[1, 2]]),
        ([], 3, []),
        ([1, 2, 3], 1, [[1], [2], [3]]),
        ([1, 2, 3, 4], 2, [[1, 2], [3, 4]]),
    ],
)
def test_the_last_batch_may_be_shorter(items, size, batches):
    assert chunk(items, size) == batches


@pytest.mark.parametrize("size", [0, -1, -5])
def test_sizes_below_one_are_rejected(size):
    with pytest.raises(ValueError):
        chunk([1, 2, 3], size)
