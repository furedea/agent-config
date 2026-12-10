from grades import letter_grade


def test_grade_bands():
    assert letter_grade(95) == "A"
    assert letter_grade(80) == "B"
    assert letter_grade(70) == "C"
    assert letter_grade(10) == "F"
