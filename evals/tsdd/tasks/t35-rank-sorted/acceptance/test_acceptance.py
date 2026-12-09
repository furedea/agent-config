from ranking import rank


def test_highest_score_first():
    assert rank([("ann", 3), ("bob", 9), ("cy", 5)]) == ["bob", "cy", "ann"]


def test_equal_scores_are_alphabetical():
    assert rank([("zoe", 5), ("bob", 9), ("amy", 5), ("max", 5)]) == ["bob", "amy", "max", "zoe"]


def test_no_players():
    assert rank([]) == []
