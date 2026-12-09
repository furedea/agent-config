import pytest

from grades import letter_grade


@pytest.mark.parametrize(
    ("score", "grade"),
    [(100, "A"), (90, "A"), (89, "B"), (79, "C"), (69, "D"), (60, "D"), (59, "F"), (0, "F")],
)
def test_grade_bands(score, grade):
    assert letter_grade(score) == grade


@pytest.mark.parametrize("score", [-1, 101, 1000])
def test_scores_outside_the_range_are_rejected(score):
    with pytest.raises(ValueError):
        letter_grade(score)
