"""The session registers Hypothesis' PRNG before any test body, so no example pays the process's garbage collection."""

import gc

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st


def test_a_property_example_does_not_collect_the_process_garbage(monkeypatch: pytest.MonkeyPatch) -> None:
    """Registering the PRNG collects the whole heap; the session's autouse fixture does it outside every budget."""
    collections: list[int] = []
    real_collect = gc.collect
    monkeypatch.setattr(gc, "collect", lambda *args, **kwargs: collections.append(1) or real_collect(*args, **kwargs))

    @settings(max_examples=5, deadline=None, derandomize=True, database=None)
    @given(st.none())
    def property_example(_value: None) -> None:
        """Stand in for the first property example of the process."""

    property_example()

    assert collections == []
