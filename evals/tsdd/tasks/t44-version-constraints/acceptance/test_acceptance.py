import pytest

from constraints import satisfies


@pytest.mark.parametrize(
    ("version", "constraint", "expected"),
    [
        ("1.5.0", ">=1.2,<2", True),
        ("2.0.0", ">=1.2,<2", False),
        ("1.1.0", ">=1.2,<2", False),
        ("1.2", "1.2,>=1.0", True),
        ("1.2.1", "1.2,>=1.0", False),
        ("3.1", ">=1.2,<2 || >=3", True),
        ("1.5", ">=1.2,<2 || >=3", True),
        ("2.5", ">=1.2,<2 || >=3", False),
        ("1.0", "==1.0 || ==2.0,<1.0", True),
        ("2.0", "==1.0 || ==2.0,<1.0", False),
        ("1.2.99", "1.2.x", True),
        ("1.2.0", "1.2.x", True),
        ("1.3.0", "1.2.x", False),
        ("1.1.9", "1.2.x", False),
        ("1.999.0", "1.x", True),
        ("2.0.0", "1.x", False),
        ("0.0.0", "*", True),
        ("9.9.9", "*", True),
        ("3.4.5", ">=4 || 3.x", True),
        ("4.0.1", ">=4 || 3.x", True),
        ("2.0", " >=1.2 , <2 || 3.x ", False),
    ],
)
def test_compound_and_wildcard_constraints(version, constraint, expected):
    assert satisfies(version, constraint) is expected


@pytest.mark.parametrize(
    "constraint",
    ["", ">=1,,<2", ">=1,", ">=1 ||", "|| >=1", ">=1.2.x", "1.x.3", "x.2", "1.2.xx", "1.2.x.x", "==1.0 || >=a"],
)
def test_malformed_compound_constraints_are_rejected(constraint):
    with pytest.raises(ValueError):
        satisfies("1.0.0", constraint)
