from ranking import rank


def test_highest_score_first():
    assert rank([("ann", 3), ("bob", 9), ("cy", 5)]) == ["bob", "cy", "ann"]


def test_the_input_is_not_changed():
    players = [("ann", 3), ("bob", 9)]
    rank(players)
    assert players == [("ann", 3), ("bob", 9)]
