import pytest

from rate_limit import RateLimiter


@pytest.mark.parametrize(("limit", "window"), [(0, 1), (1, 0)])
def test_invalid_limits_are_rejected(limit, window):
    with pytest.raises(ValueError):
        RateLimiter(limit, window)
