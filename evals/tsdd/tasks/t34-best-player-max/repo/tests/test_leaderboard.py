import pytest

from leaderboard import best_player


def test_the_highest_score_wins():
    assert best_player([("ann", 3), ("bob", 9), ("cy", 5)]) == "bob"


def test_no_entries_is_an_error():
    with pytest.raises(ValueError):
        best_player([])
