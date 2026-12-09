from retry import backoff_delays


def test_delays_double():
    assert backoff_delays(4, 0.5) == [0.5, 1, 2, 4]


def test_no_attempts_no_delays():
    assert backoff_delays(0, 1) == []
