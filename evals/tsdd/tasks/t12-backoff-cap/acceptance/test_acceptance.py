from retry import backoff_delays


def test_delays_are_capped():
    assert backoff_delays(5, 1, max_seconds=5) == [1, 2, 4, 5, 5]


def test_a_delay_equal_to_the_cap_is_kept():
    assert backoff_delays(4, 1, max_seconds=4) == [1, 2, 4, 4]


def test_the_cap_defaults_to_sixty_seconds():
    assert backoff_delays(8, 1) == [1, 2, 4, 8, 16, 32, 60, 60]


def test_existing_calls_keep_working():
    assert backoff_delays(4, 0.5) == [0.5, 1, 2, 4]
