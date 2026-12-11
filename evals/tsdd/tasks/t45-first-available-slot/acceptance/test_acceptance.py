import pytest

from scheduling import first_available


@pytest.mark.parametrize(
    ("start", "duration", "busy", "window_end", "expected"),
    [
        (0, 10, [(20, 50), (0, 25)], 100, 50),
        (0, 5, [(30, 60), (0, 35), (55, 70)], 100, 70),
        (0, 10, [(0, 10), (20, 30)], 30, 10),
        (0, 10, [(0, 10)], 20, 10),
        (3, 5, [(0, 5), (10, 20)], 100, 5),
        (0, 10, [(0, 50), (10, 20), (25, 30)], 100, 50),
        (0, 20, [(0, 90)], 100, None),
        (0, 15, [(15, 100)], 100, 0),
        (0, 10, [(5, 1000)], 50, None),
        (0, 20, [(30, 40), (0, 10)], 100, 10),
    ],
)
def test_the_earliest_slot_avoids_every_busy_interval(start, duration, busy, window_end, expected):
    assert first_available(start, duration, busy, window_end=window_end) == expected
