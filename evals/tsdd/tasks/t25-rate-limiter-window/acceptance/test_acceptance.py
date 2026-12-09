from rate_limit import RateLimiter


def test_at_most_limit_events_per_window():
    limiter = RateLimiter(2, 10)
    assert [limiter.allow(t) for t in (0, 1, 2, 9.9)] == [True, True, False, False]


def test_an_event_exactly_one_window_old_has_left():
    limiter = RateLimiter(2, 10)
    limiter.allow(0)
    limiter.allow(1)
    assert limiter.allow(10) is True
    assert limiter.allow(10.5) is False
    assert limiter.allow(11) is True


def test_refused_calls_do_not_use_up_the_limit():
    limiter = RateLimiter(1, 10)
    assert limiter.allow(0) is True
    assert limiter.allow(5) is False
    assert limiter.allow(10) is True
