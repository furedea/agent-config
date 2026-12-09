import pytest

from ranges import merge_ranges


@pytest.mark.parametrize(
    ("ranges", "merged"),
    [
        ([(1, 3), (3, 5)], [(1, 5)]),
        ([(3, 5), (1, 3)], [(1, 5)]),
        ([(1, 3), (4, 5)], [(1, 3), (4, 5)]),
        ([(1, 3), (3, 4), (4, 9), (10, 12)], [(1, 9), (10, 12)]),
        ([(1, 10), (2, 3)], [(1, 10)]),
        ([(5, 8), (1, 4), (3, 6)], [(1, 8)]),
    ],
)
def test_touching_ranges_merge_and_gaps_remain(ranges, merged):
    assert merge_ranges(ranges) == merged
