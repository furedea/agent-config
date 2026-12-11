import pytest

from scheduling import first_available


def test_without_busy_intervals_the_start_is_free():
    assert first_available(10, 15, [], window_end=100) == 10


def test_a_busy_interval_overlapping_the_start_pushes_the_slot_to_its_end():
    assert first_available(0, 10, [(0, 30)], window_end=100) == 30


def test_a_busy_interval_wholly_before_the_start_is_ignored():
    assert first_available(20, 10, [(0, 15)], window_end=100) == 20


def test_a_busy_interval_after_the_slot_does_not_move_it():
    assert first_available(0, 10, [(25, 40)], window_end=100) == 0


def test_no_slot_that_fits_before_the_window_end_returns_none():
    assert first_available(90, 15, [], window_end=100) is None


@pytest.mark.parametrize(
    ("start", "duration", "window_end"),
    [(0, 0, 100), (0, -1, 100), (10, 5, 10), (10, 5, 9)],
)
def test_an_invalid_duration_or_window_is_rejected(start, duration, window_end):
    with pytest.raises(ValueError):
        first_available(start, duration, [], window_end=window_end)
